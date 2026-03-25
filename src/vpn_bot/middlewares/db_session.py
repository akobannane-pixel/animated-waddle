"""Injects async SQLAlchemy session and service graph into handler data."""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.config.settings import Settings
from vpn_bot.di.wiring import Services, build_services
from vpn_bot.infrastructure.xray.grpc_client import XrayHandlerClient
from vpn_bot.db.session import get_session


class DbSessionMiddleware(BaseMiddleware):
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        async with get_session(self._session_factory) as session:
            data["session"] = session
            data["settings"] = self._settings
            services: Services = build_services(session, self._settings)
            data["services"] = services
            return await handler(event, data)
