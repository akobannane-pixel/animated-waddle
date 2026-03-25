"""Redis client for subscription expiry tracking and state management."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

import redis.asyncio as redis

log = logging.getLogger(__name__)


class RedisClient:
    """Async Redis client for VPN subscription lifecycle management."""

    def __init__(self, redis_url: str = "redis://localhost:6379/0") -> None:
        self._redis_url = redis_url
        self._redis: Optional[redis.Redis] = None

    async def connect(self) -> None:
        """Establish connection to Redis."""
        try:
            self._redis = await redis.from_url(self._redis_url, decode_responses=True)
            await self._redis.ping()
            log.info("Connected to Redis")
        except Exception as e:
            log.error("Failed to connect to Redis: %s", e)
            self._redis = None

    async def close(self) -> None:
        """Close Redis connection."""
        if self._redis:
            await self._redis.close()

    async def set_subscription_expiry(self, user_id: int, expiry_timestamp: float) -> bool:
        """Store subscription expiry in ZSET and metadata."""
        if not self._redis:
            return False
        try:
            # Add to sorted set (score = expiry timestamp)
            await self._redis.zadd("subscriptions:expiry", {str(user_id): expiry_timestamp})
            # Store metadata
            await self._redis.hset(
                f"subscription:{user_id}",
                mapping={"user_id": str(user_id), "expiry_timestamp": str(expiry_timestamp)}
            )
            log.debug("Set subscription expiry for user %s: %s", user_id, expiry_timestamp)
            return True
        except Exception as e:
            log.error("Error setting subscription expiry: %s", e)
            return False

    async def get_subscription_expiry(self, user_id: int) -> Optional[float]:
        """Get subscription expiry timestamp."""
        if not self._redis:
            return None
        try:
            score = await self._redis.zscore("subscriptions:expiry", str(user_id))
            return float(score) if score is not None else None
        except Exception as e:
            log.error("Error getting subscription expiry: %s", e)
            return None

    async def remove_subscription_expiry(self, user_id: int) -> bool:
        """Remove subscription from tracking."""
        if not self._redis:
            return False
        try:
            await self._redis.zrem("subscriptions:expiry", str(user_id))
            await self._redis.delete(f"subscription:{user_id}")
            log.debug("Removed subscription expiry for user %s", user_id)
            return True
        except Exception as e:
            log.error("Error removing subscription expiry: %s", e)
            return False

    async def get_expired_subscriptions(self, before_timestamp: float) -> list[int]:
        """Get all subscriptions that expired before timestamp."""
        if not self._redis:
            return []
        try:
            result = await self._redis.zrangebyscore(
                "subscriptions:expiry",
                min=0,
                max=before_timestamp,
            )
            return [int(user_id) for user_id in result]
        except Exception as e:
            log.error("Error getting expired subscriptions: %s", e)
            return []

    async def store_action_state(
        self,
        action_id: str,
        action_type: str,
        user_id: int,
        payment_ids: list[int],
        data: dict[str, Any],
    ) -> bool:
        """Store action state for potential rollback."""
        if not self._redis:
            return False
        try:
            state = {
                "action_type": action_type,
                "user_id": str(user_id),
                "payment_ids": json.dumps(payment_ids),
                "data": json.dumps(data),
                "timestamp": str(datetime.now(timezone.utc).timestamp()),
            }
            await self._redis.hset(f"action:{action_id}", mapping=state)
            # Set expiry to 24 hours
            await self._redis.expire(f"action:{action_id}", 86400)
            log.debug("Stored action state: %s", action_id)
            return True
        except Exception as e:
            log.error("Error storing action state: %s", e)
            return False

    async def get_action_state(self, action_id: str) -> Optional[dict[str, Any]]:
        """Retrieve action state for rollback."""
        if not self._redis:
            return None
        try:
            state = await self._redis.hgetall(f"action:{action_id}")
            if not state:
                return None
            return {
                "action_type": state.get("action_type"),
                "user_id": int(state.get("user_id", 0)),
                "payment_ids": json.loads(state.get("payment_ids", "[]")),
                "data": json.loads(state.get("data", "{}")),
                "timestamp": float(state.get("timestamp", 0)),
            }
        except Exception as e:
            log.error("Error getting action state: %s", e)
            return None

    async def delete_action_state(self, action_id: str) -> bool:
        """Delete action state after rollback."""
        if not self._redis:
            return False
        try:
            await self._redis.delete(f"action:{action_id}")
            return True
        except Exception as e:
            log.error("Error deleting action state: %s", e)
            return False

    async def set_pending_subscription(self, user_id: int, sub_id: int) -> bool:
        """Mark subscription as pending (added to Xray but not yet activated)."""
        if not self._redis:
            return False
        try:
            await self._redis.hset(
                f"pending_subs:{user_id}",
                "sub_id",
                str(sub_id),
            )
            return True
        except Exception as e:
            log.error("Error setting pending subscription: %s", e)
            return False

    async def get_pending_subscription(self, user_id: int) -> Optional[int]:
        """Get pending subscription ID."""
        if not self._redis:
            return None
        try:
            sub_id = await self._redis.hget(f"pending_subs:{user_id}", "sub_id")
            return int(sub_id) if sub_id else None
        except Exception as e:
            log.error("Error getting pending subscription: %s", e)
            return None

    async def clear_pending_subscription(self, user_id: int) -> bool:
        """Clear pending subscription marker."""
        if not self._redis:
            return False
        try:
            await self._redis.delete(f"pending_subs:{user_id}")
            return True
        except Exception as e:
            log.error("Error clearing pending subscription: %s", e)
            return False
