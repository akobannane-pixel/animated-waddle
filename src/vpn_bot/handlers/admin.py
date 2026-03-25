"""Admin-only: manual renewal, SBP confirmation."""

from __future__ import annotations

import asyncio
import logging
import re

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.config.settings import Settings
from vpn_bot.db.models import PaymentStatus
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
    
    await message.answer(f"Pending платежи пользователя {user_id_query}:\n{payment_list}\n\nОтправляю чеки...")
    
    # Send receipts if they exist
    for i, payment in enumerate(user_payments, 1):
        if payment.receipt_file_id:
            # Check if it's a file_id (longer) or a URL/text
            if payment.receipt_file_id.startswith("http://") or payment.receipt_file_id.startswith("https://"):
                await message.answer(f"Чек платежа #{i}: {payment.receipt_file_id}")
            elif len(payment.receipt_file_id) > 50:  # Likely a Telegram file_id
                try:
                    # Try to send as photo first
                    await message.bot.send_photo(
                        message.chat.id,
                        payment.receipt_file_id,
                        caption=f"Чек платежа #{i} (ID: {payment.id})"
                    )
                except Exception:
                    try:
                        # If not photo, try document
                        await message.bot.send_document(
                            message.chat.id,
                            payment.receipt_file_id,
                            caption=f"Чек платежа #{i} (ID: {payment.id})"
                        )
                    except Exception as e:
                        log.warning("Could not send receipt file_id %s: %s", payment.receipt_file_id, e)
                        await message.answer(f"Чек платежа #{i}: [Файл недоступен]")
            else:
                await message.answer(f"Чек платежа #{i}: {payment.receipt_file_id}")
        else:
            await message.answer(f"Платеж #{i}: чек не загружен")
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="Одобрить все", callback_data=f"adm:approve_all:{user_id_query}"),
            InlineKeyboardButton(text="Отклонить все", callback_data=f"adm:reject_all:{user_id_query}"),
        ],
    ])
    await message.answer(f"Действия для пользователя {user_id_query}:", reply_markup=kb)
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

    try:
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
        if query.message is not None:
            try:
                await query.message.answer(f"Платеж #{payment_id} подтверждён, выдана подписка пользователю {user_id}.")
            except Exception as e:
                log.error("Failed to send admin confirmation message: %s", e)

        guide_text = settings.installation_guide or (
            "🎉 Спасибо за оплату!\n\n"
            "Ваша подписка активирована. Используйте готовые конфиги или инструкции по установке в меню 'Получить VPN'."
        )
        active_sub = await services.subscriptions.get_active(user_id)
        expires_text = active_sub.expires_at.date().isoformat() if active_sub else "неизвестно"
        
        # Send user notification with error handling
        try:
            await query.bot.send_message(
                user_id,
                f"✅ Оплата подтверждена. Подписка активна до {expires_text}.\n"
                "Вы можете проверить статус или получить VPN.",
                parse_mode="HTML"
            )
        except Exception as e:
            log.error("Failed to send user notification for user_id=%s: %s", user_id, e)

        # Update button to "Оплата подтверждена"
        if query.message is not None:
            try:
                await query.message.edit_reply_markup(
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="Оплата подтверждена", callback_data="none")]
                    ])
                )
            except Exception as e:
                log.error("Error updating message: %s", e)
    except Exception as e:
        log.exception("Error in cb_approve_confirm: payment_id=%s", payment_id)
        await query.answer(f"Ошибка при одобрении: {str(e)[:50]}", show_alert=True)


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


async def _process_approve_all_background(
    user_id: int,
    user_payments: list,
    admin_id: int,
    services: Services,
    query_bot,
    action_id: str,
) -> None:
    """Background task to process approve_all with timeout protection."""
    try:
        payment_ids = [p.id for p in user_payments]
        
        # Save action state in Redis for potential rollback
        try:
            await services.payment_rollback.save_action_for_rollback(
                action_id=action_id,
                action_type="approve_all",
                user_id=user_id,
                payment_ids=payment_ids,
            )
        except Exception as e:
            log.warning("Failed to save action state for rollback: %s", e)
        
        # Execute the approval
        for payment in user_payments:
            try:
                finalized_uid = await services.payments.finalize_payment_by_id(payment.id)
                if finalized_uid is None:
                    log.warning("Failed to finalize payment %s", payment.id)
                else:
                    log.info("Payment finalized: payment_id=%s user_id=%s", payment.id, finalized_uid)
                
                await services.payments.log_admin_action(admin_id, payment.id, payment.user_id, "APPROVED")
            except Exception as e:
                log.error("Error finalizing payment %s: %s", payment.id, e)
        
        # Get subscription info
        try:
            active_sub = await services.subscriptions.get_active(user_id)
            if active_sub:
                expires_text = active_sub.expires_at.date().isoformat()
                log.info("Background: User %s has active subscription until %s", user_id, expires_text)
            else:
                expires_text = "неизвестно"
                log.warning("Background: User %s has no active subscription", user_id)
        except Exception as e:
            log.error("Background: Error getting subscription for user %s: %s", user_id, e)
            expires_text = "неизвестно"

        # Send user notification with error handling
        try:
            await query_bot.send_message(
                user_id,
                f"✅ Оплата подтверждена. Подписка активна до {expires_text}.\n"
                "Вы можете проверить статус или получить VPN.",
                parse_mode="HTML"
            )
            log.info("Background: Sent approval notification to user %s", user_id)
        except Exception as e:
            log.error("Background: Failed to send user notification for user_id=%s: %s", user_id, e)
    except Exception as e:
        log.exception("Background: Error in _process_approve_all_background: %s", e)


@router.callback_query(F.data.startswith("adm:approve_all:"))
async def cb_approve_all(query: CallbackQuery, services: Services, settings: Settings, state: FSMContext, session: AsyncSession) -> None:
    if query.from_user is None or not _is_admin(query.from_user.id, settings):
        await query.answer("Нет прав", show_alert=True)
        return
    try:
        user_id = int(query.data.split(":")[-1])
    except ValueError:
        await query.answer("Некорректный ID пользователя", show_alert=True)
        return

    try:
        user_payments = await services.payments.get_pending_payments_by_user(user_id)
        if not user_payments:
            await query.answer("Нет платежей для подтверждения", show_alert=True)
            return

        # IMMEDIATE ANSWER TO ADMIN (fixes Telegram timeout issue)
        await query.answer(f"Обработка {len(user_payments)} платежей...")
        
        # Save action_id for later
        action_id = f"approve_all:{user_id}:{query.message.message_id if query.message else 0}"
        
        # Update button with "Обработка..." immediately to show progress
        if query.message is not None:
            try:
                await query.message.edit_text(
                    f"⏳ Обработка {len(user_payments)} платежей пользователя {user_id}...",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="⏳ Обработка...", callback_data="none")]
                    ])
                )
            except Exception as e:
                log.warning("Error updating admin message to progress state: %s", e)
        
        # Launch background task (non-blocking)
        asyncio.create_task(_process_approve_all_background(
            user_id=user_id,
            user_payments=user_payments,
            admin_id=query.from_user.id,
            services=services,
            query_bot=query.bot,
            action_id=action_id,
        ))
        
        log.info("cb_approve_all: background task created for user_id=%s admin_id=%s", user_id, query.from_user.id)
    except Exception as e:
        log.exception("Error in cb_approve_all: %s", e)
        await query.answer(f"Ошибка при одобрении платежей: {str(e)[:50]}", show_alert=True)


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
    await state.update_data(
        user_id=user_id,
        message_chat_id=query.message.chat.id if query.message else None,
        message_id=query.message.message_id if query.message else None
    )
    await query.answer("Введите причину отклонения для всех платежей:")
    if query.message is not None:
        await query.message.answer("Введите причину отклонения для всех платежей пользователя:")


async def _process_reason_all_background(
    user_id: int,
    user_payments: list,
    reason: str,
    admin_id: int,
    services: Services,
    message_bot,
    message_chat_id: int | None,
    message_id: int | None,
    action_id: str,
) -> None:
    """Background task to process reject_all with timeout protection."""
    try:
        payment_ids = [p.id for p in user_payments]
        
        # Save action state in Redis for potential rollback
        try:
            await services.payment_rollback.save_action_for_rollback(
                action_id=action_id,
                action_type="reject_all",
                user_id=user_id,
                payment_ids=payment_ids,
            )
        except Exception as e:
            log.warning("Background: Failed to save action state for rollback: %s", e)
        
        # Execute rejection
        for payment in user_payments:
            try:
                await services.payments.reject_payment_by_id(payment.id, reason)
                log.info("Background: rejected payment_id=%s user_id=%s", payment.id, user_id)
                await services.payments.log_admin_action(admin_id, payment.id, payment.user_id, f"REJECTED: {reason}")
            except Exception as e:
                log.error("Background: Error rejecting payment %s: %s", payment.id, e)

        log.info("Background: rejection complete user_id=%s payments_count=%s", user_id, len(user_payments))

        # Send user notification with error handling
        try:
            await message_bot.send_message(
                user_id,
                f"❌ Ваши заявки отклонены. Причина: {reason}. Свяжитесь с поддержкой.",
                parse_mode="HTML"
            )
            log.info("Background: Sent rejection notification to user %s", user_id)
        except Exception as e:
            log.error("Background: Failed to send rejection notification to user_id=%s: %s", user_id, e)

        # Update admin message button with cancel option
        if message_chat_id and message_id:
            try:
                await message_bot.edit_message_reply_markup(
                    chat_id=message_chat_id,
                    message_id=message_id,
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="↩️ Отмена", callback_data=f"adm:rollback:{action_id}")]
                    ])
                )
                log.info("Background: Updated admin message with cancel button")
            except Exception as e:
                log.error("Background: Error editing message chat_id=%s msg_id=%s: %s", 
                         message_chat_id, message_id, e)
    except Exception as e:
        log.exception("Background: Error in _process_reason_all_background: %s", e)


@router.message(PaymentApproveStates.waiting_for_reason_all)
async def process_reason_all(message: Message, services: Services, state: FSMContext, session: AsyncSession) -> None:
    reason = message.text or "Не указана"
    data = await state.get_data()
    user_id = data.get("user_id")
    if user_id is None:
        await message.answer("Ошибка: пользователь не найден")
        await state.clear()
        return

    try:
        user_payments = await services.payments.get_pending_payments_by_user(user_id)
        if not user_payments:
            await message.answer(f"Нет платежей для отклонения у пользователя {user_id}")
            await state.clear()
            return
        
        # IMMEDIATE ANSWER TO ADMIN (fixes processing delay)
        await message.answer(f"✅ Принял причину. Отклоняю {len(user_payments)} платежей...")
        log.info("process_reason_all: accepted rejection reason user_id=%s reason=%s payments_count=%s", 
                 user_id, reason, len(user_payments))
        
        message_chat_id = data.get("message_chat_id")
        message_id = data.get("message_id")
        action_id = f"reject_all:{user_id}:{message_id or 0}"
        
        # Launch background task (non-blocking)
        asyncio.create_task(_process_reason_all_background(
            user_id=user_id,
            user_payments=user_payments,
            reason=reason,
            admin_id=message.from_user.id,
            services=services,
            message_bot=message.bot,
            message_chat_id=message_chat_id,
            message_id=message_id,
            action_id=action_id,
        ))
        
        log.info("process_reason_all: background task created for user_id=%s", user_id)
        
        await state.clear()
    except Exception as e:
        log.exception("Error in process_reason_all: user_id=%s reason=%s", user_id, reason)
        await message.answer(f"Ошибка при отклонении платежей: {str(e)[:50]}")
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

    try:
        await services.payments.reject_payment_by_id(payment_id, reason)
        await services.payments.log_admin_action(message.from_user.id, payment_id, user_id, "REJECTED", reason)

        await message.answer(f"Платеж {payment_id} отклонён. Причина: {reason}")
        
        # Send user notification with error handling
        try:
            await message.bot.send_message(
                user_id,
                f"❌ Оплата отклонена.\nПричина: {reason}",
                parse_mode="HTML"
            )
        except Exception as e:
            log.error("Failed to send rejection notification to user_id=%s: %s", user_id, e)

        # Update admin message button to "Оплата отклонена"
        if message_chat_id and message_id:
            try:
                await message.bot.edit_message_reply_markup(
                    chat_id=message_chat_id,
                    message_id=message_id,
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="Оплата отклонена", callback_data="none")]
                    ])
                )
            except Exception as e:
                log.error("Error updating admin message: %s", e)
    except Exception as e:
        log.exception("Error in process_reason_single: payment_id=%s reason=%s", payment_id, reason)
        await message.answer(f"Ошибка при отклонении платежа: {str(e)[:50]}")
    finally:
        await state.clear()


@router.callback_query(F.data.startswith("adm:quick_approve:"))
async def cb_quick_approve(query: CallbackQuery, services: Services, settings: Settings, session: AsyncSession) -> None:
    if query.from_user is None or not _is_admin(query.from_user.id, settings):
        await query.answer("Нет прав", show_alert=True)
        return
    
    try:
        payment_id = int(query.data.split(":")[-1])
    except ValueError:
        await query.answer("Некорректный ID", show_alert=True)
        return

    try:
        payment = await services.payments.get_pending_payment_by_id(payment_id)
        if payment is None or payment.status != PaymentStatus.pending:
            await query.answer("Эта кнопка больше не активна, действие уже выполнено", show_alert=True)
            return

        log.info("cb_quick_approve: processing payment_id=%s user_id=%s", payment_id, payment.user_id)

        user_id = await services.payments.finalize_payment_by_id(payment_id)
        if user_id is None:
            log.error("cb_quick_approve: finalize failed for payment_id=%s", payment_id)
            await query.answer("Ошибка подтверждения", show_alert=True)
            return

        log.info("cb_quick_approve: finalized successfully payment_id=%s user_id=%s", payment_id, user_id)

        await services.payments.log_admin_action(query.from_user.id, payment_id, user_id, "APPROVED")

        await query.answer("Оплата подтверждена.")
        
        # Get subscription info
        try:
            active_sub = await services.subscriptions.get_active(user_id)
            if active_sub:
                expires_text = active_sub.expires_at.date().isoformat()
                log.info("cb_quick_approve: subscription active until %s", expires_text)
            else:
                expires_text = "неизвестно"
                log.warning("cb_quick_approve: no active subscription for user_id=%s", user_id)
        except Exception as e:
            log.error("Error getting subscription for user %s: %s", user_id, e)
            expires_text = "неизвестно"
        
        # Send user notification with error handling
        try:
            await query.bot.send_message(
                user_id,
                f"✅ Оплата подтверждена. Подписка активна до {expires_text}.\n"
                "Вы можете проверить статус или получить VPN.",
                parse_mode="HTML"
            )
        except Exception as e:
            log.error("Failed to send user notification for user_id=%s: %s", user_id, e)

        # Update button to "Оплата подтверждена"
        if query.message is not None:
            try:
                await query.message.edit_reply_markup(
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="Оплата подтверждена", callback_data="none")]
                    ])
                )
            except Exception as e:
                log.error("Error updating message in cb_quick_approve: %s", e)
        
        log.info("cb_quick_approve: completed successfully payment_id=%s user_id=%s", payment_id, user_id)
    except Exception as e:
        log.exception("Error in cb_quick_approve: payment_id=%s", payment_id)
        await query.answer(f"Ошибка при одобрении: {str(e)[:50]}", show_alert=True)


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


@router.callback_query(F.data == "none")
async def cb_inactive_button(query: CallbackQuery) -> None:
    """Handle clicks on inactive/already-processed buttons."""
    await query.answer("Эта кнопка больше не активна, действие уже выполнено", show_alert=True)


@router.callback_query(F.data.startswith("adm:rollback:"))
async def cb_rollback(query: CallbackQuery, services: Services, settings: Settings) -> None:
    """Execute rollback of payment actions - restore to pending and remove subscriptions."""
    if query.from_user is None or not _is_admin(query.from_user.id, settings):
        await query.answer("Нет прав", show_alert=True)
        return
    
    try:
        action_id = query.data.split(":", 1)[1]
    except (ValueError, IndexError):
        await query.answer("Некорректный ID действия", show_alert=True)
        return
    
    try:
        # Perform rollback with error handling
        result = await services.payment_rollback.perform_rollback(action_id)
        
        if result:
            await query.answer("Действие успешно отменено")
            # Update message to remove button with error handling
            if query.message is not None:
                try:
                    await query.message.edit_reply_markup(reply_markup=None)
                except Exception as e:
                    log.error("Error editing message in cb_rollback: %s", e)
                
                try:
                    await query.message.answer("↩️ Действие отменено. Платежи возвращены в статус pending.")
                except Exception as e:
                    log.error("Error sending rollback confirmation: %s", e)
        else:
            await query.answer("Ошибка при отмене действия", show_alert=True)
            log.warning("Rollback failed for action_id=%s", action_id)
    except Exception as e:
        log.exception("Error in cb_rollback: action_id=%s", action_id)
        await query.answer(f"Ошибка при отмене: {str(e)[:50]}", show_alert=True)
