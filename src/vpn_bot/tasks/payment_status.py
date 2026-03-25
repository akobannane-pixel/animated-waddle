"""Background task: check CryptoBot invoices and auto-finalize."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.config.settings import Settings
from vpn_bot.db.session import get_session
from vpn_bot.infrastructure.xray.grpc_client import XrayHandlerClient
from vpn_bot.repositories.payment_repository import PaymentRepository
from vpn_bot.services.payment_service import PaymentService
from vpn_bot.services.subscription_service import SubscriptionService

log = logging.getLogger(__name__)


async def run_payment_polling_loop(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    interval_sec: int = 60,
) -> None:
    while True:
        try:
            async with get_session(session_factory) as session:
                repo = PaymentRepository(session)
                pending = await repo.list_pending_cryptobot()
                for pay in pending:
                    try:
                        pay_svc = PaymentService(session, settings, SubscriptionService(session, settings))
                        status = await pay_svc.check_cryptobot_payment(pay.id)
                        if status == None:
                            continue
                        if status == pay.status:
                            continue
                        log.info("CryptoBot payment status update: %s -> %s", pay.id, status)
                    except Exception:
                        log.exception("Failed check cand invoice %s", pay.id)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("payment polling loop tick failed")

        await asyncio.sleep(interval_sec)
