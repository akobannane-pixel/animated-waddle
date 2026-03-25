from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.db.models import Subscription


class SubscriptionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_active_for_user(self, user_id: int) -> Subscription | None:
        now = datetime.now(timezone.utc)
        stmt = (
            select(Subscription)
            .where(
                Subscription.user_id == user_id,
                Subscription.is_active.is_(True),
                Subscription.expires_at > now,
            )
            .order_by(Subscription.expires_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_latest_for_user(self, user_id: int) -> Subscription | None:
        stmt = (
            select(Subscription)
            .where(Subscription.user_id == user_id)
            .order_by(Subscription.id.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_uuid(self, vless_uuid: str) -> Subscription | None:
        stmt = select(Subscription).where(Subscription.vless_uuid == vless_uuid)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def uuid_exists(self, vless_uuid: str) -> bool:
        return await self.get_by_uuid(vless_uuid) is not None

    async def xray_email_exists(self, email: str) -> bool:
        stmt = select(Subscription.id).where(Subscription.xray_email == email)
        return (await self._session.execute(stmt)).scalar_one_or_none() is not None

    async def add(self, sub: Subscription) -> Subscription:
        self._session.add(sub)
        await self._session.flush()
        return sub

    async def list_expired_active(self, before: datetime) -> list[Subscription]:
        stmt = select(Subscription).where(
            Subscription.is_active.is_(True),
            Subscription.expires_at <= before,
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def deactivate(self, sub: Subscription) -> None:
        sub.is_active = False
        await self._session.flush()

    async def has_history(self, user_id: int) -> bool:
        from sqlalchemy import exists
        stmt = select(exists().where(Subscription.user_id == user_id))
        return (await self._session.execute(stmt)).scalar()

    async def reactivate(self, sub: Subscription) -> None:
        """Reactivate a deactivated subscription."""
        sub.is_active = True
        await self._session.flush()

    async def get_by_id(self, sub_id: int) -> Subscription | None:
        return await self._session.get(Subscription, sub_id)
