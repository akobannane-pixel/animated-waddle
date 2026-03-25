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
            return None
        if pay.status == PaymentStatus.completed:
            return PaymentStatus.completed
        if not pay.external_id:
            return None

        try:
            status = await self._crypto.check_invoice(pay.external_id)
        except Exception:
            log.exception("error checking cryptobot invoice %s", pay.external_id)
            return None

        if status == "paid":
            await self._payments.mark_completed(pay)
            await self._subs.extend_subscription(pay.user_id)
            log.info("CryptoBot payment marked completed id=%s user=%s", payment_id, pay.user_id)
            return PaymentStatus.completed
        if status in ("cancelled", "expired", "rejected"):
            await self._payments.mark_failed(pay)
            return PaymentStatus.failed

        return PaymentStatus.pending

    async def get_pending_payment_by_id(self, payment_id: int):
        return await self._payments.get_pending_by_id(payment_id)

    async def get_pending_payments_for_user(self, user_id: int):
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
        if pay is None or pay.status == PaymentStatus.completed:
            return None
        await self._payments.mark_completed(pay)
        await self._subs.extend_subscription(pay.user_id)
        log.info("Payment finalized id=%s user=%s", payment_id, pay.user_id)
        return pay.user_id

    async def complete_payment_and_grant(self, payment_id: int, expected_user_id: int) -> bool:
        pay = await self._payments.get(payment_id)
        if pay is None or pay.user_id != expected_user_id:
            log.warning("complete_payment invalid pay=%s user=%s", payment_id, expected_user_id)
            return False
        uid = await self.finalize_payment_by_id(payment_id)
        return uid is not None
