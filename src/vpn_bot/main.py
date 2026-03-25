"""
Entrypoint: polling, DB init, DI middleware, background expiry task.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import sys
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.exceptions import TelegramNetworkError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.config.settings import get_settings
from vpn_bot.db.base import Base
from vpn_bot.db.session import create_engine, create_session_factory, migrate_db
from vpn_bot.handlers import setup_routers
from vpn_bot.infrastructure.telegram_session import TelegramBotSession
from vpn_bot.infrastructure.xray.grpc_client import XrayHandlerClient
from vpn_bot.infrastructure.xray.xray_utils import XrayUtils
from vpn_bot.middlewares.db_session import DbSessionMiddleware
from vpn_bot.tasks.payment_status import run_payment_polling_loop
from vpn_bot.tasks.subscription_expiry import run_subscription_expiry_loop

log = logging.getLogger(__name__)


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def _ensure_sqlite_parent_dir(url: str) -> None:
    m = re.match(r"sqlite\+aiosqlite:///(.+)", url)
    if not m:
        return
    path = Path(m.group(1))
    if not path.is_absolute():
        path = Path.cwd() / path
    path.parent.mkdir(parents=True, exist_ok=True)


async def async_main() -> None:
    settings = get_settings()
    _configure_logging(settings.log_level)
    _ensure_sqlite_parent_dir(settings.database_url)

    engine = create_engine(settings)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await migrate_db(engine)
    session_factory = create_session_factory(engine)

    bot_props = DefaultBotProperties(parse_mode=ParseMode.HTML)
    if settings.telegram_proxy or settings.telegram_ipv4_only:
        log.info(
            "Telegram Bot API: TELEGRAM_PROXY=%r TELEGRAM_IPV4_ONLY=%s",
            settings.telegram_proxy,
            settings.telegram_ipv4_only,
        )
        session = TelegramBotSession(
            proxy=settings.telegram_proxy,
            ipv4_only=settings.telegram_ipv4_only,
        )
        bot = Bot(settings.bot_token, session=session, default=bot_props)
    else:
        bot = Bot(settings.bot_token, default=bot_props)
    dp = Dispatcher(storage=MemoryStorage())
    dp.update.middleware(DbSessionMiddleware(session_factory, settings))
    dp.include_router(setup_routers())

    expiry_task = asyncio.create_task(
        run_subscription_expiry_loop(session_factory, settings),
        name="subscription_expiry",
    )
    payment_poll_task = asyncio.create_task(
        run_payment_polling_loop(session_factory, settings),
        name="payment_polling",
    )
    log.info("Bot starting (DB=%s)", settings.database_url)
    try:
        await dp.start_polling(bot)
    except TelegramNetworkError:
        log.exception("Нет доступа к api.telegram.org (сеть, файрвол или нужен прокси).")
        print(
            "\n---\n"
            "Не достучаться до Telegram API (часто WinError 10054 = DPI/провайдер рвёт TLS).\n"
            "1) В Clash/v2rayN включи TUN / системный прокси И добавь в .env строку с локальным HTTP-портом:\n"
            "   TELEGRAM_PROXY=http://127.0.0.1:7890\n"
            "   (порт посмотри в настройках клиента; после правки снова install_deps.bat — нужен пакет aiohttp-socks)\n"
            "2) Либо запускай бота на VPS, где api.telegram.org не режется.\n"
            "3) Опционально попробуй только IPv4: TELEGRAM_IPV4_ONLY=true\n"
            "---\n"
        )
        raise
    finally:
        expiry_task.cancel()
        payment_poll_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await expiry_task
        await engine.dispose()


def main() -> None:
    # Proactor + TLS к api.telegram.org на части сборок Windows даёт WinError 121
    # («Превышен таймаут семафора»). Selector loop обычно стабильнее для aiohttp.
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(async_main())


if __name__ == "__main__":
    main()
