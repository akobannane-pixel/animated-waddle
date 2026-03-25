"""Subscription lifecycle: create, extend, expire, Xray sync."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.config.settings import Settings
from vpn_bot.db.models import Subscription
from vpn_bot.infrastructure.xray.grpc_client import XrayHandlerClient
from vpn_bot.infrastructure.redis_client import RedisClient
from vpn_bot.repositories.subscription_repository import SubscriptionRepository

log = logging.getLogger(__name__)

# Timeout for Xray gRPC operations (seconds)
XRAY_OPERATION_TIMEOUT = 5


class SubscriptionService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        redis_client: RedisClient | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._subs = SubscriptionRepository(session)
        self._xray = XrayHandlerClient(settings)
        self._redis = redis_client

    async def get_active(self, user_id: int) -> Subscription | None:
        return await self._subs.get_active_for_user(user_id)

    async def is_active(self, user_id: int) -> bool:
        return await self.get_active(user_id) is not None

    async def has_history(self, user_id: int) -> bool:
        return await self._subs.has_history(user_id)

    async def _allocate_unique_uuid(self) -> str:
        """Reserve a new VLESS UUID; DB unique index prevents duplicates."""
        for _ in range(32):
            candidate = str(uuid.uuid4())
            if not await self._subs.uuid_exists(candidate):
                return candidate
        raise RuntimeError("Could not allocate unique VLESS UUID")

    async def activate_new_subscription(self, user_id: int) -> Subscription:
        """
        Creates subscription row and adds user to Xray.
        `xray_email` must be unique in Xray inbound — we reuse UUID string.
        """
        vless_uuid = await self._allocate_unique_uuid()
        xray_email = vless_uuid
        now = datetime.now(timezone.utc)
        expires = now + timedelta(days=self._settings.subscription_days)
        sub = Subscription(
            user_id=user_id,
            vless_uuid=vless_uuid,
            xray_email=xray_email,
            expires_at=expires,
            is_active=True,
        )
        try:
            await self._subs.add(sub)
        except IntegrityError:
            log.exception("UUID collision on insert (unexpected)")
            raise
        
        log.info("Created subscription in DB: sub_id=%s user_id=%s uuid=%s expiry=%s", sub.id, user_id, vless_uuid, expires.isoformat())
        
        # Add user to Xray
        xray_added = False
        try:
            await asyncio.wait_for(
                self._xray.add_vless_user(vless_uuid, xray_email),
                timeout=XRAY_OPERATION_TIMEOUT
            )
            xray_added = True
            log.info("Added user to Xray sub_id=%s user_id=%s uuid=%s", sub.id, user_id, vless_uuid)
        except asyncio.TimeoutError:
            log.error("Timeout adding user to Xray sub_id=%s user_id=%s uuid=%s (timeout=%.1fs)", 
                     sub.id, user_id, vless_uuid, XRAY_OPERATION_TIMEOUT)
            # Continue anyway - subscription is created even if Xray fails
        except Exception as e:
            log.error("Error adding user to Xray sub_id=%s: %s", sub.id, e)
            # Continue anyway - subscription is created even if Xray fails
        
        # Store in Redis
        redis_set = False
        if self._redis:
            try:
                expiry_ts = expires.timestamp()
                await self._redis.set_subscription_expiry(user_id, expiry_ts)
                redis_set = True
                log.info("Set subscription expiry in Redis for user %s: %s", user_id, expiry_ts)
            except Exception as e:
                log.error("Error setting Redis expiry for user %s: %s", user_id, e)
        
        log.info("Activated subscription user_id=%s sub_id=%s (xray=%s redis=%s)", user_id, sub.id, xray_added, redis_set)
        return sub

    async def extend_subscription(self, user_id: int, days: int | None = None) -> Subscription:
        """Manual renewal: extend active period or reactivate last profile after expiry."""
        days = days if days is not None else self._settings.subscription_days
        now = datetime.now(timezone.utc)
        active = await self._subs.get_active_for_user(user_id)
        if active:
            # DB may contain naive timestamps for existing records.
            expires_at = active.expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            else:
                expires_at = expires_at.astimezone(timezone.utc)

            base = expires_at if expires_at > now else now
            active.expires_at = base + timedelta(days=days)
            active.is_active = True
            await self._session.flush()
            
            # Ensure user is in Xray
            xray_ok = False
            try:
                await asyncio.wait_for(
                    self._xray.add_vless_user(active.vless_uuid, active.xray_email),
                    timeout=XRAY_OPERATION_TIMEOUT
                )
                xray_ok = True
                log.info("Extended subscription: Re-added user to Xray sub_id=%s uuid=%s", active.id, active.vless_uuid)
            except asyncio.TimeoutError:
                log.error("Extended subscription: Xray timeout adding user sub_id=%s uuid=%s (timeout=%.1fs)", 
                         active.id, active.vless_uuid, XRAY_OPERATION_TIMEOUT)
            except Exception as e:
                log.error("Extended subscription: Error adding user to Xray sub_id=%s: %s", active.id, e)
            
            # Update in Redis
            redis_ok = False
            if self._redis:
                try:
                    expiry_ts = active.expires_at.timestamp()
                    await self._redis.set_subscription_expiry(user_id, expiry_ts)
                    redis_ok = True
                    log.info("Extended subscription: Updated Redis expiry user_id=%s ts=%s", user_id, expiry_ts)
                except Exception as e:
                    log.error("Extended subscription: Error with Redis user_id=%s: %s", user_id, e)
            
            log.info("Extended subscription SUCCESS: user_id=%s sub_id=%s expires=%s (xray=%s redis=%s)", 
                     user_id, active.id, active.expires_at.isoformat(), xray_ok, redis_ok)
            return active

        last = await self._subs.get_latest_for_user(user_id)
        if last is not None:
            last.expires_at = now + timedelta(days=days)
            last.is_active = True
            await self._session.flush()
            
            # Re-add to Xray if previously removed
            try:
                await asyncio.wait_for(
                    self._xray.add_vless_user(last.vless_uuid, last.xray_email),
                    timeout=XRAY_OPERATION_TIMEOUT
                )
                log.info("Re-added user to Xray sub_id=%s", last.id)
            except asyncio.TimeoutError:
                log.error("Re-add to Xray timeout for sub_id=%s (timeout=%.1fs)", last.id, XRAY_OPERATION_TIMEOUT)
            except Exception:
                log.exception("Error adding user to Xray sub_id=%s", last.id)
            
            # Update in Redis
            if self._redis:
                expiry_ts = last.expires_at.timestamp()
                await self._redis.set_subscription_expiry(user_id, expiry_ts)
                await self._redis.clear_pending_subscription(user_id)
            
            log.info("Reactivated subscription user_id=%s sub_id=%s", user_id, last.id)
            return last

        return await self.activate_new_subscription(user_id)

    async def deactivate_and_remove_xray(self, sub: Subscription) -> None:
        """Deactivate subscription and remove user from Xray."""
        if sub.is_active:
            await self._subs.deactivate(sub)
        
        # Remove from Xray
        try:
            await asyncio.wait_for(
                self._xray.remove_vless_user(sub.xray_email),
                timeout=XRAY_OPERATION_TIMEOUT
            )
            log.info("Removed user from Xray sub_id=%s", sub.id)
        except asyncio.TimeoutError:
            log.error("Remove from Xray timeout for sub_id=%s (timeout=%.1fs)", sub.id, XRAY_OPERATION_TIMEOUT)
        except Exception:
            log.exception("Error removing user from Xray sub_id=%s", sub.id)
        
        # Remove from Redis
        if self._redis:
            await self._redis.remove_subscription_expiry(sub.user_id)
        
        log.info("Deactivated subscription sub_id=%s", sub.id)

    async def rollback_subscription_activation(self, user_id: int) -> bool:
        """Rollback subscription activation - delete from Xray and DB."""
        active = await self._subs.get_active_for_user(user_id)
        if active is None:
            log.warning("No active subscription to rollback for user_id=%s", user_id)
            return False
        
        # Remove from Xray
        try:
            await asyncio.wait_for(
                self._xray.remove_vless_user(active.xray_email),
                timeout=XRAY_OPERATION_TIMEOUT
            )
            log.info("Rolled back Xray user sub_id=%s", active.id)
        except asyncio.TimeoutError:
            log.error("Rollback Xray timeout for sub_id=%s (timeout=%.1fs)", active.id, XRAY_OPERATION_TIMEOUT)
        except Exception:
            log.exception("Error rolling back Xray sub_id=%s", active.id)
        
        # Mark as inactive in DB
        await self._subs.deactivate(active)
        
        # Remove from Redis
        if self._redis:
            await self._redis.remove_subscription_expiry(user_id)
            await self._redis.clear_pending_subscription(user_id)
        
        log.info("Rolled back subscription activation user_id=%s sub_id=%s", user_id, active.id)
        return True

    async def rollback_subscription_rejection(self, user_id: int) -> bool:
        """Rollback subscription rejection - reactivate in Xray."""
        last = await self._subs.get_latest_for_user(user_id)
        if last is None or last.is_active:
            log.warning("Invalid subscription state for rejection rollback user_id=%s", user_id)
            return False
        
        # Reactivate in DB
        await self._subs.reactivate(last)
        
        # Re-add to Xray
        try:
            await asyncio.wait_for(
                self._xray.add_vless_user(last.vless_uuid, last.xray_email),
                timeout=XRAY_OPERATION_TIMEOUT
            )
            log.info("Rolled back Xray user sub_id=%s", last.id)
        except asyncio.TimeoutError:
            log.error("Rollback rejection Xray timeout for sub_id=%s (timeout=%.1fs)", last.id, XRAY_OPERATION_TIMEOUT)
        except Exception:
            log.exception("Error rolling back Xray sub_id=%s", last.id)
        
        # Update Redis
        if self._redis:
            expiry_ts = last.expires_at.timestamp()
            await self._redis.set_subscription_expiry(user_id, expiry_ts)
        
        log.info("Rolled back subscription rejection user_id=%s sub_id=%s", user_id, last.id)
        return True
