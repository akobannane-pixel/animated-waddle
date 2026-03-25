from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.db.models import Session as UserSession


class SessionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_user(self, user_id: int) -> UserSession | None:
        stmt = select(UserSession).where(UserSession.user_id == user_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def upsert_touch(self, user_id: int, session_uuid: str, ip: str | None) -> UserSession:
        row = await self.get_by_user(user_id)
        now = datetime.now(timezone.utc)
        if row is None:
            row = UserSession(
                user_id=user_id,
                session_uuid=session_uuid,
                last_ip=ip,
                last_seen_at=now,
            )
            self._session.add(row)
        else:
            row.last_ip = ip or row.last_ip
            row.last_seen_at = now
            row.session_uuid = session_uuid
        await self._session.flush()
        return row
