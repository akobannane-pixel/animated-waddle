"""Payment rollback and action state management."""

from __future__ import annotations

import logging
from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.db.models import PaymentStatus
from vpn_bot.infrastructure.redis_client import RedisClient
from vpn_bot.repositories.payment_repository import PaymentRepository
from vpn_bot.services.subscription_service import SubscriptionService

log = logging.getLogger(__name__)


class PaymentRollbackService:
    """Manages rollback of payment actions and subscription state."""

    def __init__(
        self,
        session: AsyncSession,
        redis_client: RedisClient,
        subscription_service: SubscriptionService,
    ) -> None:
        self._session = session
        self._redis = redis_client
        self._subs = subscription_service
        self._payments = PaymentRepository(session)

    async def rollback_approve_all(
        self,
        user_id: int,
        payment_ids: list[int],
    ) -> bool:
        """Rollback approval of all payments - return to pending and remove subscriptions."""
        try:
            # Restore payments to pending
            for payment_id in payment_ids:
                payment = await self._payments.get(payment_id)
                if payment and payment.status == PaymentStatus.completed:
                    await self._payments.mark_pending(payment)
                    log.info("Restored payment to pending: %s", payment_id)
            
            # Rollback subscription activation
            await self._subs.rollback_subscription_activation(user_id)
            
            log.info("Rolled back approve_all for user %s", user_id)
            return True
        except Exception:
            log.exception("Error rolling back approve_all for user %s", user_id)
            return False

    async def rollback_reject_all(
        self,
        user_id: int,
        payment_ids: list[int],
    ) -> bool:
        """Rollback rejection of all payments - return to pending and reactivate subscriptions."""
        try:
            # Restore payments to pending
            for payment_id in payment_ids:
                payment = await self._payments.get(payment_id)
                if payment and payment.status == PaymentStatus.failed:
                    await self._payments.mark_pending(payment)
                    log.info("Restored payment to pending: %s", payment_id)
            
            # Rollback subscription rejection
            await self._subs.rollback_subscription_rejection(user_id)
            
            log.info("Rolled back reject_all for user %s", user_id)
            return True
        except Exception:
            log.exception("Error rolling back reject_all for user %s", user_id)
            return False

    async def save_action_for_rollback(
        self,
        action_id: str,
        action_type: str,  # "approve_all" or "reject_all"
        user_id: int,
        payment_ids: list[int],
    ) -> bool:
        """Save action state in Redis for later rollback."""
        data = {
            "user_id": user_id,
            "payment_ids": payment_ids,
        }
        return await self._redis.store_action_state(
            action_id=action_id,
            action_type=action_type,
            user_id=user_id,
            payment_ids=payment_ids,
            data=data,
        )

    async def perform_rollback(self, action_id: str) -> bool:
        """Execute rollback based on saved action state."""
        state = await self._redis.get_action_state(action_id)
        if not state:
            log.warning("No action state found for rollback: %s", action_id)
            return False
        
        action_type = state.get("action_type")
        user_id = state.get("user_id")
        payment_ids = state.get("payment_ids", [])
        
        if action_type == "approve_all":
            result = await self.rollback_approve_all(user_id, payment_ids)
        elif action_type == "reject_all":
            result = await self.rollback_reject_all(user_id, payment_ids)
        else:
            log.error("Unknown action type for rollback: %s", action_type)
            return False
        
        # Flush session after rollback
        if result:
            await self._session.commit()
            await self._redis.delete_action_state(action_id)
            log.info("Successfully rolled back action %s", action_id)
        
        return result
