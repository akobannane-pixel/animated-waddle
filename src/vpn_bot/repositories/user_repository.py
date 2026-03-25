from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.db.models import User


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, user_id: int) -> User | None:
        return await self._session.get(User, user_id)

    async def upsert_from_telegram(
        self,
        user_id: int,
        username: str | None,
        first_name: str | None,
        language_code: str | None,
    ) -> User:
        user = await self.get_by_id(user_id)
        if user is None:
            user = User(
                id=user_id,
                username=username,
                first_name=first_name,
                language_code=language_code,
            )
            self._session.add(user)
            await self._session.flush()
            return user
        user.username = username
        user.first_name = first_name
        user.language_code = language_code
        await self._session.flush()
        return user

    async def set_blocked(self, user_id: int, blocked: bool) -> None:
        user = await self.get_by_id(user_id)
        if user:
            user.is_blocked = blocked
            await self._session.flush()
