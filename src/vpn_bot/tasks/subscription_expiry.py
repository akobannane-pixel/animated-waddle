"""
Background job: deactivate expired subscriptions and remove users from Xray.
Uses Redis ZSET for stateless tracking across server restarts.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from aiogram import Bot
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.config.settings import Settings
from vpn_bot.db.session import get_session
from vpn_bot.infrastructure.redis_client import RedisClient
from vpn_bot.db.models import Subscription
from vpn_bot.repositories.subscription_repository import SubscriptionRepository
from vpn_bot.services.subscription_service import SubscriptionService

log = logging.getLogger(__name__)


async def run_subscription_expiry_loop(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    interval_sec: int = 300,
) -> None:
    """
    The Reaper: Background task that checks Redis for expired subscriptions
    and removes them from Xray. Runs every `interval_sec` seconds.
    """
    bot = Bot(token=settings.bot_token)
    redis_client = RedisClient(redis_url=settings.redis_url)
    await redis_client.connect()
    
    while True:
        try:
            now = datetime.now(timezone.utc)
            now_ts = now.timestamp()
            
            # Get expired subscriptions from Redis
            expired_user_ids = await redis_client.get_expired_subscriptions(now_ts)
            
            if expired_user_ids:
                log.info("Found %d expired subscriptions in Redis", len(expired_user_ids))
            
            # Process each expired subscription
            for user_id in expired_user_ids:
                async with get_session(session_factory) as session:
                    try:
                        # Find the subscription in DB
                        repo = SubscriptionRepository(session)
                        active = await repo.get_active_for_user(user_id)
                        
                        if active is None:
                            # Subscription not found in DB, just remove from Redis
                            await redis_client.remove_subscription_expiry(user_id)
                            log.info("Subscription not found in DB for user %s, cleaned from Redis", user_id)
                            continue
                        
                        # Check if it's actually expired
                        if active.expires_at > now:
                            log.warning("Subscription not actually expired for user %s, skipping", user_id)
                            continue
                        
                        # Deactivate and remove from Xray
                        sub_svc = SubscriptionService(session, settings, redis_client)
                        await sub_svc.deactivate_and_remove_xray(active)
                        
                        # Commit DB changes
                        await session.commit()
                        
                        # Notify user
                        try:
                            await bot.send_message(
                                user_id,
                                "⏰ <b>Ваша подписка истекла</b>\n\n"
                                "Срок действия вашего VPN закончился. "
                                "Для продолжения использования обновите подписку в меню 'Купить подписку'.",
                                parse_mode="HTML"
                            )
                        except Exception as e:
                            log.warning("Could not notify user %s about expiry: %s", user_id, e)
                        
                        log.info("Successfully expired and removed subscription for user %s", user_id)
                    
                    except Exception:
                        log.exception("Error processing expiry for user %s", user_id)
                        await session.rollback()
        
        except asyncio.CancelledError:
            await redis_client.close()
            raise
        except Exception:
            log.exception("Unexpected error in expiry loop")
        
        await asyncio.sleep(interval_sec)
    
    await redis_client.close()
