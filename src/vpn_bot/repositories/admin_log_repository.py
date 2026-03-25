from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.db.models import AdminLog


class AdminLogRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, admin_id: int, payment_id: int, user_id: int, action: str, note: str | None = None) -> AdminLog:
        log = AdminLog(
            admin_id=admin_id,
            payment_id=payment_id,
            user_id=user_id,
            action=action,
            note=note,
        )
        self._session.add(log)
        await self._session.flush()
        return log
