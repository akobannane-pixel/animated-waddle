"""
Background job: deactivate expired subscriptions and remove users from Xray.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.config.settings import Settings
from vpn_bot.db.session import get_session
from vpn_bot.infrastructure.xray.grpc_client import XrayHandlerClient
from vpn_bot.db.models import Subscription
from vpn_bot.repositories.subscription_repository import SubscriptionRepository
from vpn_bot.services.subscription_service import SubscriptionService

log = logging.getLogger(__name__)


async def run_subscription_expiry_loop(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    interval_sec: int = 300,
) -> None:
    """Runs until cancelled (e.g. on bot shutdown)."""
    while True:
        try:
            now = datetime.now(timezone.utc)
            async with get_session(session_factory) as session:
                repo = SubscriptionRepository(session)
                expired = await repo.list_expired_active(now)
            for sub in expired:
                async with get_session(session_factory) as session:
                    try:
                        row = await session.get(Subscription, sub.id)
                        if row is None or not row.is_active or row.expires_at > now:
                            continue
                        sub_svc = SubscriptionService(session, settings)
                        await sub_svc.deactivate_and_remove_xray(row)
                        log.info("Expired subscription sub_id=%s user_id=%s", row.id, row.user_id)
                    except Exception:
                        log.exception("expire sub_id=%s", getattr(sub, "id", "?"))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("expiry loop tick failed")
        await asyncio.sleep(interval_sec)
