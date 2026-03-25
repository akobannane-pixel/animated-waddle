"""Orchestrates stub payment providers and subscription activation."""

from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.config.settings import Settings
from vpn_bot.db.models import Payment, PaymentProvider, PaymentStatus
from vpn_bot.infrastructure.payments.cryptobot import CryptoBotPaymentGateway
from vpn_bot.infrastructure.payments.sbp import BankManualGateway
from vpn_bot.repositories.admin_log_repository import AdminLogRepository
from vpn_bot.repositories.payment_repository import PaymentRepository
from vpn_bot.services.subscription_service import SubscriptionService

log = logging.getLogger(__name__)


class PaymentService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        subscription_service: SubscriptionService,
    ) -> None:
        self._session = session
        self._settings = settings
        self._subs = subscription_service
        self._payments = PaymentRepository(session)
        self._admin_logs = AdminLogRepository(session)
        self._crypto = CryptoBotPaymentGateway(settings.cryptobot_api_token)
        self._bank = BankManualGateway(settings.bank_account_recipient, settings.bank_name, settings.bank_card, settings.support_username, settings.payment_instructions)

    async def get(self, payment_id: int) -> Payment | None:
        return await self._payments.get(payment_id)

    async def set_receipt_file(self, payment_id: int, file_id: str) -> bool:
        return await self._payments.set_receipt_file(payment_id, file_id)

    async def _user_has_history(self, user_id: int) -> bool:
        return await self._payments.has_history(user_id) or await self._subs.has_history(user_id)

    def _get_price(self, user_id: int) -> tuple[int, str]:
        from datetime import date

        is_existing = False
        # caller should await `has_history` first for correctness in async flow.
        return (self._settings.subscription_price, f"{self._settings.subscription_price} RUB")

    async def _resolve_price(self, user_id: int) -> tuple[int, str]:
        from datetime import date

        if await self._user_has_history(user_id):
            return self._settings.subscription_price, f"{self._settings.subscription_price} RUB"

        now = date.today()
        if now <= self._settings.promo_end_date_obj:
            return self._settings.subscription_promo_price, f"{self._settings.subscription_promo_price} RUB"

        return self._settings.subscription_price, f"{self._settings.subscription_price} RUB"

    async def start_cryptobot(self, user_id: int) -> tuple[Payment, str]:
        amount, label = await self._resolve_price(user_id)
        inv = await self._crypto.create_invoice(user_id, amount, label)
        pay = Payment(
            user_id=user_id,
            provider=PaymentProvider.cryptobot,
            status=PaymentStatus.pending,
            amount_label=label,
            external_id=inv.invoice_id,
            meta=inv.pay_url,
        )
        await self._payments.add(pay)
        return pay, inv.pay_url

    async def start_bank(self, user_id: int) -> tuple[Payment, str, str]:
        amount, label = await self._resolve_price(user_id)
        instr = self._bank.build_instructions(user_id, label)
        pay = Payment(
            user_id=user_id,
            provider=PaymentProvider.bank,
            status=PaymentStatus.pending,
            amount_label=label,
            external_id=instr.reference,
            meta=instr.hint,
        )
        await self._payments.add(pay)
        return pay, instr.reference, instr.hint

    async def attach_bank_receipt(self, payment_id: int, file_id: str) -> bool:
        pay = await self._payments.get(payment_id)
        if pay is None or pay.provider != PaymentProvider.bank:
            return False
        return await self._payments.append_receipt(payment_id, file_id)

    async def check_cryptobot_payment(self, payment_id: int) -> PaymentStatus | None:
        pay = await self._payments.get(payment_id)
        if pay is None or pay.provider != PaymentProvider.cryptobot:
            log.debug("check_cryptobot_payment: payment not found or wrong provider id=%s", payment_id)
            return None
        if pay.status == PaymentStatus.completed:
            log.debug("check_cryptobot_payment: already completed id=%s", payment_id)
            return PaymentStatus.completed
        if not pay.external_id:
            log.warning("check_cryptobot_payment: no external_id id=%s", payment_id)
            return None

        try:
            status = await self._crypto.check_invoice(pay.external_id)
            log.debug("check_cryptobot_payment: got status from crypto id=%s status=%s", payment_id, status)
        except Exception as e:
            log.exception("error checking cryptobot invoice id=%s external_id=%s", payment_id, pay.external_id)
            return None

        if status == "paid":
            log.info("check_cryptobot_payment: payment marked paid id=%s user=%s", payment_id, pay.user_id)
            await self._payments.mark_completed(pay)
            sub = await self._subs.extend_subscription(pay.user_id)
            log.info("check_cryptobot_payment: extended subscription id=%s sub_id=%s", payment_id, sub.id)
            return PaymentStatus.completed
        if status in ("cancelled", "expired", "rejected"):
            log.info("check_cryptobot_payment: payment %s id=%s", status, payment_id)
            await self._payments.mark_failed(pay)
            return PaymentStatus.failed

        log.debug("check_cryptobot_payment: status still pending id=%s status=%s", payment_id, status)
        return PaymentStatus.pending

    async def get_pending_payment_by_id(self, payment_id: int):
        return await self._payments.get_pending_by_id(payment_id)

    async def get_pending_payments_for_user(self, user_id: int):
        return await self._payments.get_pending_for_user(user_id)

    async def get_pending_payments_by_user(self, user_id: int):
        """Alias for get_pending_payments_for_user."""
        return await self._payments.get_pending_for_user(user_id)

    async def log_admin_action(self, admin_id: int, payment_id: int, user_id: int, action: str, note: str | None = None) -> None:
        await self._admin_logs.add(admin_id, payment_id, user_id, action, note)
        log.info("Админ %s %s платеж %s для пользователя %s", admin_id, action, payment_id, user_id)

    async def reject_payment_by_id(self, payment_id: int, reason: str | None = None) -> bool:
        pay = await self._payments.get(payment_id)
        if pay is None or pay.status != PaymentStatus.pending:
            return False
        await self._payments.mark_failed(pay)
        if reason:
            await self._payments.set_admin_notes(payment_id, reason)
        log.info("Payment rejected id=%s user=%s", payment_id, pay.user_id)
        return True

    async def finalize_payment_by_id(self, payment_id: int) -> int | None:
        pay = await self._payments.get(payment_id)
        if pay is None:
            log.warning("finalize_payment_by_id: payment not found id=%s", payment_id)
            return None
        if pay.status == PaymentStatus.completed:
            log.warning("finalize_payment_by_id: payment already completed id=%s", payment_id)
            return None
        
        log.info("finalize_payment_by_id START: id=%s user_id=%s status=%s", payment_id, pay.user_id, pay.status)
        
        # Mark as completed
        try:
            await self._payments.mark_completed(pay)
            log.info("finalize_payment_by_id: marked as completed id=%s", payment_id)
        except Exception as e:
            log.error("finalize_payment_by_id: Error marking completed id=%s: %s", payment_id, e)
            raise
        
        # Extend subscription
        try:
            sub = await self._subs.extend_subscription(pay.user_id)
            log.info("finalize_payment_by_id: extended subscription id=%s sub_id=%s user_id=%s expires=%s", 
                     payment_id, sub.id, pay.user_id, sub.expires_at.isoformat())
        except Exception as e:
            log.error("finalize_payment_by_id: Error extending subscription id=%s user_id=%s: %s", 
                      payment_id, pay.user_id, e)
            raise
        
        log.info("finalize_payment_by_id SUCCESS: id=%s user_id=%s", payment_id, pay.user_id)
        return pay.user_id

    async def complete_payment_and_grant(self, payment_id: int, expected_user_id: int) -> bool:
        pay = await self._payments.get(payment_id)
        if pay is None or pay.user_id != expected_user_id:
            log.warning("complete_payment invalid pay=%s user=%s", payment_id, expected_user_id)
            return False
        uid = await self.finalize_payment_by_id(payment_id)
        return uid is not None
