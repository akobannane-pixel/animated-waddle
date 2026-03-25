"""Manual bank payment instructions and reference builder."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass
class BankPaymentInstructions:
    reference: str
    hint: str


class BankManualGateway:
    def __init__(
        self,
        bank_account: str,
        bank_name: str,
        bank_card: str,
        support_username: str,
        payment_instructions: str = "Переведите средства и прикрепите чек."
    ) -> None:
        self._bank_account = bank_account or "НЕ_УКАЗАН"
        self._bank_name = bank_name or "НЕ_УКАЗАН"
        self._bank_card = bank_card or "НЕ_УКАЗАН"
        self._support_username = support_username or "@support"
        self._payment_instructions = payment_instructions

    def build_instructions(self, user_id: int, amount_label: str) -> BankPaymentInstructions:
        reference = f"BANK-{user_id}-{uuid.uuid4().hex[:8].upper()}"
        hint = (
            f"<b>💳 Реквизиты для перевода:</b>\n\n"
            f"<code>{self._bank_card}</code>\n\n"
            f"👤 <b>Получатель:</b> <b>{self._bank_account}</b>\n"
            f"🏦 <b>Банк:</b> {self._bank_name}\n"
            f"💰 <b>Сумма:</b> {amount_label}\n"
            f"📝 <b>Назначение платежа:</b> <code>{reference}</code>\n\n"
            f"{self._payment_instructions}\n\n"
            f"📞 Поддержка: {self._support_username}"
        )


        log.debug("Bank reference %s for user %s", reference, user_id)
        return BankPaymentInstructions(reference=reference, hint=hint)
