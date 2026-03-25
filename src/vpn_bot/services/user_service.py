from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.repositories.user_repository import UserRepository


class UserService:
    def __init__(self, session: AsyncSession) -> None:
        self._users = UserRepository(session)

    async def touch_user(
        self,
        user_id: int,
        username: str | None,
        first_name: str | None,
        language_code: str | None,
    ):
        return await self._users.upsert_from_telegram(user_id, username, first_name, language_code)
