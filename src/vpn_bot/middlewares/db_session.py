"""Injects async SQLAlchemy session and service graph into handler data."""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.config.settings import Settings
from vpn_bot.di.wiring import Services, build_services
from vpn_bot.infrastructure.redis_client import RedisClient
from vpn_bot.db.session import get_session

log = logging.getLogger(__name__)


class DbSessionMiddleware(BaseMiddleware):
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._redis_client: RedisClient | None = None

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        # Lazy-initialize Redis client
        if self._redis_client is None:
            self._redis_client = RedisClient(redis_url=self._settings.redis_url)
            try:
                await self._redis_client.connect()
            except Exception:
                log.exception("Failed to connect to Redis, continuing without it")
                self._redis_client = None
        
        async with get_session(self._session_factory) as session:
            data["session"] = session
            data["settings"] = self._settings
            services: Services = build_services(session, self._settings, self._redis_client)
            data["services"] = services
            return await handler(event, data)
