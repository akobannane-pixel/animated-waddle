"""
Anti-sharing: device cap + IP observation hooks.

IP tracking from Xray is not wired here — extend `record_connection` from your
stats API or access logs.
"""

from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.config.settings import Settings
from vpn_bot.repositories.device_repository import DeviceRepository
from vpn_bot.repositories.session_repository import SessionRepository

log = logging.getLogger(__name__)


class AntiSharingService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._settings = settings
        self._devices = DeviceRepository(session)
        self._sessions = SessionRepository(session)

    async def ensure_can_register_device(self, user_id: int, fingerprint: str) -> bool:
        existing = await self._devices.get_by_fingerprint(user_id, fingerprint)
        if existing is not None:
            return True
        count = await self._devices.count_for_user(user_id)
        if count >= self._settings.max_devices_per_user:
            return False
        return True

    async def register_device(self,
        user_id: int,
        fingerprint: str,
        subscription_id: int | None,
        ip: str | None,
    ) -> None:
        await self._devices.upsert_touch(user_id, fingerprint, subscription_id, ip)

    async def ensure_user_session(self, user_id: int, ip: str | None) -> None:
        import uuid

        row = await self._sessions.get_by_user(user_id)
        if row is None:
            session_uuid = str(uuid.uuid4())
        else:
            session_uuid = row.session_uuid
        await self._sessions.upsert_touch(user_id, session_uuid, ip)

    async def record_connection_stub(self, user_id: int, ip: str | None) -> None:
        """
        Placeholder: persist suspicious activity, notify admin, etc.
        Wire this to your analytics pipeline.
        """
        log.info("anti_sharing.record_connection user_id=%s ip=%s", user_id, ip)
