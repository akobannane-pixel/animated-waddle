"""Admin-only: manual renewal, SBP confirmation."""

from __future__ import annotations

import logging
import re

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.config.settings import Settings
from vpn_bot.di.wiring import Services
from vpn_bot.repositories.payment_repository import PaymentRepository

log = logging.getLogger(__name__)

router = Router(name="admin")

_EXTEND_RE = re.compile(r"^/extend\s+(\d+)(?:\s+(\d+))?\s*$")


class PaymentApproveStates(StatesGroup):
    waiting_for_id = State()
    waiting_for_reason_all = State()
    waiting_for_reason_single = State()


def _is_admin(user_id: int, settings: Settings) -> bool:
    return user_id in settings.admin_id_set


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext, settings: Settings) -> None:
    if message.from_user is None or not _is_admin(message.from_user.id, settings):
        await message.answer("Команда только для администратора.")
        return
    await state.clear()
    await message.answer("Действие отменено.")
async def cmd_extend(message: Message, services: Services, settings: Settings) -> None:
    if message.from_user is None or not _is_admin(message.from_user.id, settings):
        await message.answer("Команда только для администратора.")
        return
    m = _EXTEND_RE.match(message.text or "")
    if not m:
        await message.answer("Формат: /extend <telegram_user_id> [дней]")
        return
    uid = int(m.group(1))
    days = int(m.group(2)) if m.group(2) else settings.subscription_days
    try:
        sub = await services.subscriptions.extend_subscription(uid, days)
    except Exception:
        log.exception("admin extend")
        await message.answer("Ошибка продления.")
        return
    await message.answer(
        f"Пользователь {uid} продлён на {days} дн.\n"
        f"sub_id={sub.id}, активна до {sub.expires_at.isoformat()}"
    )


@router.message(Command("pending"))
async def cmd_pending(message: Message, session: AsyncSession, settings: Settings) -> None:
    if message.from_user is None or not _is_admin(message.from_user.id, settings):
        await message.answer("Команда только для администратора.")
        return
    repo = PaymentRepository(session)
    pending = await repo.list_pending_manual()
    count = len(pending)
    if not pending:
        await message.answer("Всего ожидают подтверждения: 0 заявок\nНет ожидающих заявок на ручную оплату.")
        return
    lines = [
        f"#{i+1} user={p.user_id} provider={p.provider.value} ref={p.external_id} сумма={p.amount_label}"
        for i, p in enumerate(pending)
    ]

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить по ID пользователя", callback_data="adm:approve_by_id")],
        [InlineKeyboardButton(text="🔄 Обновить", callback_data="adm:pending_refresh")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_action")],
    ])

    await message.answer(
        f"Ожидают подтверждения: {count} заявок\n" + "\n".join(lines) + "\n\nВведите ID пользователя для одобрения всех его pending платежей:",
        reply_markup=kb,
    )


@router.callback_query(F.data == "adm:pending_refresh")
async def cb_pending_refresh(query: CallbackQuery, session: AsyncSession, settings: Settings) -> None:
    if query.from_user is None or not _is_admin(query.from_user.id, settings):
        await query.answer("Нет прав", show_alert=True)
        return

    repo = PaymentRepository(session)
    pending = await repo.list_pending_manual()
    count = len(pending)

    lines = [
        f"#{i+1} user={p.user_id} provider={p.provider.value} ref={p.external_id} сумма={p.amount_label}"
        for i, p in enumerate(pending)
    ]

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить по ID пользователя", callback_data="adm:approve_by_id")],
        [InlineKeyboardButton(text="🔄 Обновить", callback_data="adm:pending_refresh")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_action")],
    ])

    await query.message.edit_text(
        f"Ожидают подтверждения: {count} заявок\n" + "\n".join(lines) + "\n\nВведите ID пользователя для одобрения всех его pending платежей:",
        reply_markup=kb,
    )
    await query.answer()


@router.callback_query(F.data == "adm:approve_by_id")
async def cb_approve_by_id(query: CallbackQuery, state: FSMContext, settings: Settings) -> None:
    if query.from_user is None or not _is_admin(query.from_user.id, settings):
        await query.answer("Нет прав", show_alert=True)
        return
    await state.set_state(PaymentApproveStates.waiting_for_id)
    await query.message.answer("Введите ID пользователя для одобрения всех его pending платежей:")
    await query.answer()


@router.message(PaymentApproveStates.waiting_for_id)
async def process_approve_id(
    message: Message,
    state: FSMContext,
    services: Services,
    settings: Settings,
) -> None:
    if message.from_user is None or not _is_admin(message.from_user.id, settings):
        await message.answer("Команда только для администратора.")
        return

    text = (message.text or "").strip()
    if not text.isdigit():
        await message.answer("Нужно ввести числовой ID пользователя.")
        await state.clear()
        return
    user_id_query = int(text)

    user_payments = await services.payments.get_pending_payments_for_user(user_id_query)
    if not user_payments:
        await message.answer("У пользователя нет pending-заявок.")
        await state.clear()
        return

    # Show list of payments
    payment_list = "\n".join([
        f"#{i+1} user={p.user_id} provider={p.provider.value} ref={p.external_id} сумма={p.amount_label}"
        for i, p in enumerate(user_payments)
    ])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="Одобрить все", callback_data=f"adm:approve_all:{user_id_query}"),
            InlineKeyboardButton(text="Отклонить все", callback_data=f"adm:reject_all:{user_id_query}"),
            InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_action"),
        ],
    ])
    await message.answer(f"Pending платежи пользователя {user_id_query}:\n{payment_list}", reply_markup=kb)
    await state.clear()


@router.callback_query(F.data.startswith("adm:approve_confirm:"))
async def cb_approve_confirm(query: CallbackQuery, services: Services, settings: Settings) -> None:
    if query.from_user is None:
        await query.answer()
        return
    try:
        payment_id = int(query.data.split(":")[-1])
    except (ValueError, IndexError):
        await query.answer("Некорректный ID платежа", show_alert=True)
        return

    payment = await services.payments.get_pending_payment_by_id(payment_id)
    if payment is None or payment.status != PaymentStatus.pending:
        await query.answer("Эта кнопка больше не активна, действие уже выполнено", show_alert=True)
        return

    user_id = await services.payments.finalize_payment_by_id(payment_id)
    if user_id is None:
        await query.answer("Ошибка подтверждения", show_alert=True)
        await state.clear()
        return

    await services.payments.log_admin_action(query.from_user.id, payment_id, payment.user_id, "APPROVED")

    await query.answer("Оплата подтверждена.")
    if query.message is not None:
        await query.message.answer(f"Платеж #{payment_id} подтверждён, выдана подписка пользователю {user_id}.")

    guide_text = settings.installation_guide or (
        "🎉 Спасибо за оплату!<br><br>"
        "Ваша подписка активирована. Используйте готовые конфиги или инструкции по установке в меню 'Получить VPN'."
    )
    active_sub = await services.subscriptions.get_active(user_id)
    expires_text = active_sub.expires_at.date().isoformat() if active_sub else "неизвестно"
    await query.bot.send_message(
        user_id,
        f"✅ Оплата подтверждена. Подписка активна до {expires_text}.\n"
        "Вы можете проверить статус или получить VPN.",
        parse_mode="HTML"
    )

    # Update button to "Оплата подтверждена"
    if query.message is not None:
        await query.message.edit_reply_markup(
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="Оплата подтверждена", callback_data="none")]
            ])
        )


@router.callback_query(F.data.startswith("adm:approve_reject:"))
async def cb_approve_reject(query: CallbackQuery, services: Services, state: FSMContext) -> None:
    if query.from_user is None:
        await query.answer()
        return
    try:
        payment_id = int(query.data.split(":")[-1])
    except (ValueError, IndexError):
        await query.answer("Некорректный ID платежа", show_alert=True)
        return

    pending_payment = await services.payments.get_pending_payment_by_id(payment_id)
    if pending_payment is None or pending_payment.status != PaymentStatus.pending:
        await query.answer("Эта кнопка больше не активна, действие уже выполнено", show_alert=True)
        return

    await state.set_state(PaymentApproveStates.waiting_for_reason_single)
    await state.update_data(payment_id=payment_id, user_id=pending_payment.user_id, message_chat_id=query.message.chat.id, message_id=query.message.message_id)
    await query.answer("Введите причину отклонения этой заявки:")
    if query.message is not None:
        await query.message.answer("Введите причину отклонения этой заявки:")


@router.callback_query(F.data.startswith("adm:approve_all:"))
async def cb_approve_all(query: CallbackQuery, services: Services, settings: Settings) -> None:
    if query.from_user is None or not _is_admin(query.from_user.id, settings):
        await query.answer("Нет прав", show_alert=True)
        return
    try:
        user_id = int(query.data.split(":")[-1])
    except ValueError:
        await query.answer("Некорректный ID пользователя", show_alert=True)
        return

    user_payments = await services.payments.get_pending_payments_by_user(user_id)
    if not user_payments:
        await query.answer("Нет платежей для подтверждения", show_alert=True)
        return

    for payment in user_payments:
        await services.payments.finalize_payment_by_id(payment.id)
        await services.payments.log_admin_action(query.from_user.id, payment.id, payment.user_id, "APPROVED")

    active_sub = await services.subscriptions.get_active(user_id)
    expires_text = active_sub.expires_at.date().isoformat() if active_sub else "неизвестно"

    await query.answer("Все платежи одобрены")
    if query.message is not None:
        await query.message.edit_text(
            f"Все pending платежи пользователя {user_id} одобрены.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="Оплата подтверждена", callback_data="none")]
            ])
        )

    await query.bot.send_message(
        user_id,
        f"✅ Оплата подтверждена. Подписка активна до {expires_text}.\n"
        "Вы можете проверить статус или получить VPN.",
    )


@router.callback_query(F.data.startswith("adm:reject_all:"))
async def cb_reject_all(query: CallbackQuery, services: Services, settings: Settings, state: FSMContext) -> None:
    if query.from_user is None or not _is_admin(query.from_user.id, settings):
        await query.answer("Нет прав", show_alert=True)
        return
    try:
        user_id = int(query.data.split(":")[-1])
    except ValueError:
        await query.answer("Некорректный ID пользователя", show_alert=True)
        return

    user_payments = await services.payments.get_pending_payments_by_user(user_id)
    if not user_payments:
        await query.answer("Нет платежей для подтверждения", show_alert=True)
        return

    await state.set_state(PaymentApproveStates.waiting_for_reason_all)
    await state.update_data(user_id=user_id, message_chat_id=query.message.chat.id, message_id=query.message.message_id)
    await query.answer("Введите причину отклонения для всех платежей:")
    if query.message is not None:
        await query.message.answer("Введите причину отклонения для всех платежей пользователя:")


@router.message(PaymentApproveStates.waiting_for_reason_all)
async def process_reason_all(message: Message, services: Services, state: FSMContext) -> None:
    reason = message.text or "Не указана"
    data = await state.get_data()
    user_id = data.get("user_id")
    if user_id is None:
        await message.answer("Ошибка: пользователь не найден")
        await state.clear()
        return

    user_payments = await services.payments.get_pending_payments_by_user(user_id)
    for payment in user_payments:
        await services.payments.reject_payment_by_id(payment.id, reason)
        await services.payments.log_admin_action(message.from_user.id, payment.id, payment.user_id, f"REJECTED: {reason}")

    await message.answer(f"Все pending платежи пользователя {user_id} отклонены с причиной: {reason}")

    await message.bot.send_message(
        user_id,
        f"❌ Ваши заявки отклонены. Причина: {reason}. Свяжитесь с поддержкой.",
    )

    # Update admin message button to "Оплата отклонена"
    message_chat_id = data.get("message_chat_id")
    message_id = data.get("message_id")
    if message_chat_id and message_id:
        await message.bot.edit_message_reply_markup(
            chat_id=message_chat_id,
            message_id=message_id,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="Оплата отклонена", callback_data="none")]
            ])
        )

    await state.clear()


@router.message(PaymentApproveStates.waiting_for_reason_single)
async def process_reason_single(message: Message, services: Services, state: FSMContext) -> None:
    if message.from_user is None:
        return

    reason = message.text or "Не указана"
    data = await state.get_data()
    payment_id = data.get("payment_id")
    user_id = data.get("user_id")
    message_chat_id = data.get("message_chat_id")
    message_id = data.get("message_id")
    if payment_id is None or user_id is None:
        await message.answer("Ошибка: данные платежа не найдены")
        await state.clear()
        return

    await services.payments.reject_payment_by_id(payment_id, reason)
    await services.payments.log_admin_action(message.from_user.id, payment_id, user_id, "REJECTED", reason)

    await message.answer(f"Платеж {payment_id} отклонён. Причина: {reason}")
    await message.bot.send_message(
        user_id,
        f"❌ Оплата отклонена.\nПричина: {reason}",
    )

    # Update admin message button to "Оплата отклонена"
    if message_chat_id and message_id:
        await message.bot.edit_message_reply_markup(
            chat_id=message_chat_id,
            message_id=message_id,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="Оплата отклонена", callback_data="none")]
            ])
        )

    await state.clear()


@router.callback_query(F.data.startswith("adm:quick_approve:"))
async def cb_quick_approve(query: CallbackQuery, services: Services, settings: Settings) -> None:
    if query.from_user is None or not _is_admin(query.from_user.id, settings):
        await query.answer("Нет прав", show_alert=True)
        return
    try:
        payment_id = int(query.data.split(":")[-1])
    except ValueError:
        await query.answer("Некорректный ID", show_alert=True)
        return

    payment = await services.payments.get_pending_payment_by_id(payment_id)
    if payment is None or payment.status != PaymentStatus.pending:
        await query.answer("Эта кнопка больше не активна, действие уже выполнено", show_alert=True)
        return

    user_id = await services.payments.finalize_payment_by_id(payment_id)
    if user_id is None:
        await query.answer("Ошибка подтверждения", show_alert=True)
        return

    await services.payments.log_admin_action(query.from_user.id, payment_id, payment.user_id, "APPROVED")

    await query.answer("Оплата подтверждена.")
    active_sub = await services.subscriptions.get_active(payment.user_id)
    expires_text = active_sub.expires_at.date().isoformat() if active_sub else "неизвестно"
    await query.bot.send_message(
        user_id,
        f"✅ Оплата подтверждена. Подписка активна до {expires_text}.\n"
        "Вы можете проверить статус или получить VPN.",
    )

    # Update button to "Оплата подтверждена"
    if query.message is not None:
        await query.message.edit_reply_markup(
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="Оплата подтверждена", callback_data="none")]
            ])
        )


@router.callback_query(F.data.startswith("adm:quick_reject:"))
async def cb_quick_reject(query: CallbackQuery, services: Services, settings: Settings, state: FSMContext) -> None:
    if query.from_user is None or not _is_admin(query.from_user.id, settings):
        await query.answer("Нет прав", show_alert=True)
        return
    try:
        payment_id = int(query.data.split(":")[-1])
    except ValueError:
        await query.answer("Некорректный ID", show_alert=True)
        return

    payment = await services.payments.get_pending_payment_by_id(payment_id)
    if payment is None or payment.status != PaymentStatus.pending:
        await query.answer("Эта кнопка больше не активна, действие уже выполнено", show_alert=True)
        return

    await state.set_state(PaymentApproveStates.waiting_for_reason_single)
    await state.update_data(payment_id=payment_id, user_id=payment.user_id, message_chat_id=query.message.chat.id, message_id=query.message.message_id)
    await query.answer("Введите причину отклонения этой заявки:")
    if query.message is not None:
        await query.message.answer("Введите причину отклонения этой заявки:")


@router.callback_query(F.data == "cancel_action")
async def cb_cancel_action(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await query.answer("Действие отменено")
    if query.message is not None:
        await query.message.edit_reply_markup(reply_markup=None)
