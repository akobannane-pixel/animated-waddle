"""
Кастомная aiohttp-сессия для Bot API: IPv4-only (обход части проблем с IPv6/DPI).

Прокси в aiogram задаётся строкой; для HTTP(S)/SOCKS нужен пакет aiohttp-socks.
"""

from __future__ import annotations

import socket
from typing import Any

from aiogram.client.session.aiohttp import AiohttpSession


class TelegramBotSession(AiohttpSession):
    """AiohttpSession с опциональным family=AF_INET."""

    def __init__(
        self,
        proxy: str | None = None,
        *,
        ipv4_only: bool = False,
        limit: int = 100,
        **kwargs: Any,
    ) -> None:
        super().__init__(proxy=proxy, limit=limit, **kwargs)
        if ipv4_only:
            self._connector_init = dict(self._connector_init)
            self._connector_init["family"] = socket.AF_INET
            self._should_reset_connector = True
