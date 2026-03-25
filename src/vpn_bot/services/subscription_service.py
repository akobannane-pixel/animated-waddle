"""Subscription lifecycle: create, extend, expire, Xray sync."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.config.settings import Settings
from vpn_bot.db.models import Subscription
from vpn_bot.infrastructure.xray.grpc_client import XrayHandlerClient
from vpn_bot.repositories.subscription_repository import SubscriptionRepository

log = logging.getLogger(__name__)


class SubscriptionService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
    ) -> None:
        self._session = session
        self._settings = settings
        self._subs = SubscriptionRepository(session)

    async def get_active(self, user_id: int) -> Subscription | None:
        return await self._subs.get_active_for_user(user_id)

    async def is_active(self, user_id: int) -> bool:
        return await self.get_active(user_id) is not None

    async def has_history(self, user_id: int) -> bool:
        return await self._subs.has_history(user_id)

    async def _allocate_unique_uuid(self) -> str:
        """Reserve a new VLESS UUID; DB unique index prevents duplicates."""
        for _ in range(32):
            candidate = str(uuid.uuid4())
            if not await self._subs.uuid_exists(candidate):
                return candidate
        raise RuntimeError("Could not allocate unique VLESS UUID")

    async def activate_new_subscription(self, user_id: int) -> Subscription:
        """
        Creates subscription row without Xray interaction (external management).
        `xray_email` must be unique in Xray inbound — we reuse UUID string.
        """
        vless_uuid = await self._allocate_unique_uuid()
        xray_email = vless_uuid
        now = datetime.now(timezone.utc)
        expires = now + timedelta(days=self._settings.subscription_days)
        sub = Subscription(
            user_id=user_id,
            vless_uuid=vless_uuid,
            xray_email=xray_email,
            expires_at=expires,
            is_active=True,
        )
        try:
            await self._subs.add(sub)
        except IntegrityError:
            log.exception("UUID collision on insert (unexpected)")
            raise
        log.info("Activated subscription user_id=%s sub_id=%s", user_id, sub.id)
        return sub

    async def extend_subscription(self, user_id: int, days: int | None = None) -> Subscription:
        """Manual renewal: extend active period or reactivate last profile after expiry."""
        days = days if days is not None else self._settings.subscription_days
        now = datetime.now(timezone.utc)
        active = await self._subs.get_active_for_user(user_id)
        if active:
            # DB may contain naive timestamps for existing records.
            expires_at = active.expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            else:
                expires_at = expires_at.astimezone(timezone.utc)

            base = expires_at if expires_at > now else now
            active.expires_at = base + timedelta(days=days)
            active.is_active = True
            await self._session.flush()
            log.info("Extended subscription user_id=%s sub_id=%s", user_id, active.id)
            return active

        last = await self._subs.get_latest_for_user(user_id)
        if last is not None:
            last.expires_at = now + timedelta(days=days)
            last.is_active = True
            await self._session.flush()
            log.info("Reactivated subscription user_id=%s sub_id=%s", user_id, last.id)
            return last

        return await self.activate_new_subscription(user_id)

    async def deactivate_and_remove_xray(self, sub: Subscription) -> None:
        if sub.is_active:
            await self._subs.deactivate(sub)
        log.info("Deactivated subscription sub_id=%s", sub.id)
