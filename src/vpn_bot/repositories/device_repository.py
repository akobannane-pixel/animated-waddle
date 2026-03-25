from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.db.models import Device


class DeviceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def count_for_user(self, user_id: int) -> int:
        stmt = select(func.count()).select_from(Device).where(Device.user_id == user_id)
        return int((await self._session.execute(stmt)).scalar_one())

    async def get_by_fingerprint(self, user_id: int, fingerprint: str) -> Device | None:
        stmt = select(Device).where(Device.user_id == user_id, Device.fingerprint == fingerprint)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def upsert_touch(
        self,
        user_id: int,
        fingerprint: str,
        subscription_id: int | None,
        ip: str | None,
    ) -> Device:
        dev = await self.get_by_fingerprint(user_id, fingerprint)
        now = datetime.now(timezone.utc)
        if dev is None:
            dev = Device(
                user_id=user_id,
                fingerprint=fingerprint,
                subscription_id=subscription_id,
                last_ip=ip,
                last_seen_at=now,
            )
            self._session.add(dev)
        else:
            dev.last_ip = ip
            dev.last_seen_at = now
            if subscription_id is not None:
                dev.subscription_id = subscription_id
        await self._session.flush()
        return dev
