from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.db.models import Payment, PaymentProvider, PaymentStatus


class PaymentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, payment_id: int) -> Payment | None:
        return await self._session.get(Payment, payment_id)

    async def get_pending_by_id(self, payment_id: int) -> Payment | None:
        stmt = select(Payment).where(Payment.id == payment_id, Payment.status == PaymentStatus.pending)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_pending_for_user(self, user_id: int) -> list[Payment]:
        stmt = select(Payment).where(Payment.user_id == user_id, Payment.status == PaymentStatus.pending)
        return list((await self._session.execute(stmt)).scalars().all())

    async def add(self, payment: Payment) -> Payment:
        self._session.add(payment)
        await self._session.flush()
        return payment

    async def mark_completed(self, payment: Payment) -> None:
        payment.status = PaymentStatus.completed
        payment.completed_at = datetime.now(timezone.utc)
        await self._session.flush()

    async def mark_failed(self, payment: Payment) -> None:
        payment.status = PaymentStatus.failed
        payment.completed_at = datetime.now(timezone.utc)
        await self._session.flush()

    async def list_pending_manual(self) -> list[Payment]:
        stmt = select(Payment).where(
            Payment.provider.in_([PaymentProvider.sbp, PaymentProvider.bank]),
            Payment.status == PaymentStatus.pending,
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_pending_cryptobot(self) -> list[Payment]:
        stmt = select(Payment).where(
            Payment.provider == PaymentProvider.cryptobot,
            Payment.status == PaymentStatus.pending,
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def has_history(self, user_id: int) -> bool:
        from sqlalchemy import exists
        stmt = select(exists().where(Payment.user_id == user_id))
        return (await self._session.execute(stmt)).scalar()

    async def set_receipt_file(self, payment_id: int, file_id: str) -> bool:
        pay = await self.get(payment_id)
        if pay is None:
            return False
        pay.receipt_file_id = file_id
        await self._session.flush()
        return True

    async def set_admin_notes(self, payment_id: int, note: str) -> bool:
        pay = await self.get(payment_id)
        if pay is None:
            return False
        pay.admin_notes = note
        await self._session.flush()
        return True

    async def update_meta(self, payment_id: int, meta_json: str) -> bool:
        pay = await self.get(payment_id)
        if pay is None:
            return False
        pay.meta = meta_json
        await self._session.flush()
        return True

    async def mark_pending(self, payment: Payment) -> None:
        """Restore payment to pending status (for rollback)."""
        payment.status = PaymentStatus.pending
        payment.completed_at = None
        await self._session.flush()

    async def get_completed_for_user(self, user_id: int) -> list[Payment]:
        """Get all completed/failed payments for user."""
        stmt = select(Payment).where(
            Payment.user_id == user_id,
            Payment.status.in_([PaymentStatus.completed, PaymentStatus.failed])
        )
        return list((await self._session.execute(stmt)).scalars().all())

