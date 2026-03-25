"""Purchase flow, subscription status, VPN link."""

from __future__ import annotations

import logging
import re

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from vpn_bot.config.settings import Settings
from vpn_bot.db.models import PaymentProvider, PaymentStatus
from vpn_bot.di.wiring import Services

log = logging.getLogger(__name__)

router = Router(name="subscription")


class PaymentStates(StatesGroup):
    waiting_for_receipt = State()


async def _reply_from_callback(query: CallbackQuery, text: str, **kwargs) -> None:
    if query.message is not None:
        await query.message.answer(text, **kwargs)
    elif query.from_user is not None:
        await query.bot.send_message(query.from_user.id, text, **kwargs)


def _pay_method_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="CryptoBot", callback_data="pay:crypto"))
    b.row(InlineKeyboardButton(text="Банковский перевод", callback_data="pay:bank"))
    return b.as_markup()


@router.message(F.text == "Купить подписку")
async def buy_entry(message: Message, settings: Settings) -> None:
    await message.answer(
        f"Выберите способ оплаты. Текущий тариф: {settings.subscription_days} дней, "
        f"{settings.subscription_price_label}. Новым пользователям {settings.subscription_promo_price} руб до {settings.promo_end_date}.",
        reply_markup=_pay_method_kb(),
    )


@router.callback_query(F.data == "pay:crypto")
async def pay_cryptobot(
    query: CallbackQuery,
    services: Services,
    settings: Settings,
) -> None:
    if query.from_user is None:
        await query.answer()
        return
    try:
        pay, url = await services.payments.start_cryptobot(query.from_user.id)
    except Exception:
        log.exception("start_cryptobot")
        await query.answer("Ошибка создания платежа", show_alert=True)
        return

    text = (
        f"Счёт CryptoBot: #{pay.id}\n"
        f"Сумма: {pay.amount_label}\n"
        f"Ссылка для оплаты: {url}\n"
        "После оплаты нажмите кнопку ниже для проверки статуса."
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Я оплатил", callback_data=f"pay:crypto_done:{pay.id}")],
        ]
    )
    await _reply_from_callback(query, text, reply_markup=kb)
    await query.answer()


@router.callback_query(F.data.startswith("pay:crypto_done:"))
async def pay_cryptobot_done(query: CallbackQuery, services: Services, settings: Settings) -> None:
    if query.from_user is None:
        await query.answer()
        return
    try:
        pid = int(query.data.split(":")[-1])
    except ValueError:
        await query.answer("Некорректный платёж", show_alert=True)
        return
    try:
        status = await services.payments.check_cryptobot_payment(pid)
    except Exception:
        log.exception("check_cryptobot payment")
        await query.answer("Ошибка проверки оплаты", show_alert=True)
        return

    if status == PaymentStatus.completed:
        guide_text = settings.installation_guide or (
            "🎉 Спасибо за оплату!\n\n"
            "Ваша подписка активирована. Используйте готовые конфиги или инструкции по установке в меню 'Получить VPN'."
        )
        try:
            await query.bot.send_message(query.from_user.id, guide_text, parse_mode="HTML")
        except Exception as e:
            log.error("Failed to send guide to user_id=%s: %s", query.from_user.id, e)
        await _reply_from_callback(query, "Оплата подтверждена, подписка активирована.")
        await query.answer("Готово")
        return

    if status == PaymentStatus.failed:
        await _reply_from_callback(query, "Платеж отклонен или просрочен. Свяжитесь с поддержкой.")
        await query.answer("Платеж неуспешен")
        return

    await _reply_from_callback(query, "Платеж пока не найден как подтверждённый. Проверьте позже.")
    await query.answer("Ожидание")


@router.callback_query(F.data == "pay:bank")
async def pay_bank(query: CallbackQuery, services: Services, settings: Settings) -> None:
    if query.from_user is None:
        await query.answer()
        return
    try:
        pay, ref, hint = await services.payments.start_bank(query.from_user.id)
    except Exception:
        log.exception("start_bank")
        await query.answer("Ошибка создания заявки", show_alert=True)
        return

    admins_note = ""
    if settings.admin_ids:
        admins_note = (
            "\n\n<i>Администратор уточнит деталь после поступления средств.</i>"
        )

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить оплату", callback_data=f"pay:bank_done:{pay.id}")],
    ])

    await _reply_from_callback(
        query,
        f"{hint}{admins_note}\n\nОплатите и отправьте чек или ссылку на перевод для подтверждения.\n\n<i>ID платежа в боте: #{pay.id}</i>",
        parse_mode="HTML",
        reply_markup=kb,
    )

    # Notify admins with error handling
    if settings.admin_id_set:
        for admin_id in settings.admin_id_set:
            try:
                await query.bot.send_message(
                    admin_id,
                    f"<b>🆕 Новая заявка на банковский перевод</b>\n"
                    f"👤 Пользователь: {query.from_user.id}\n"
                    f"🆔 Платеж: #{pay.id}\n"
                    f"💰 Сумма: {payment.amount_label}\n"
                    f"📝 Назначение: <code>{payment.external_id}</code>\n"
                    f"/pendiing - показать все ожидающие платежи\n\n"
                    f"Ожидается чек от пользователя.",
                    parse_mode="HTML"
                )
            except Exception as e:
                log.error("Failed to notify admin %s about new bank transfer request: %s", admin_id, e)

    await query.answer()


@router.callback_query(F.data.startswith("pay:bank_done:"))
async def pay_bank_done(query: CallbackQuery, services: Services, settings: Settings, state: FSMContext) -> None:
    if query.from_user is None:
        await query.answer()
        return
    try:
        pid = int(query.data.split(":")[-1])
    except ValueError:
        await query.answer("Некорректный платёж", show_alert=True)
        return

    payment = await services.payments.get(pid)
    if payment is None:
        await query.answer("Платеж не найден", show_alert=True)
        return

    await state.set_state(PaymentStates.waiting_for_receipt)
    await state.update_data(payment_id=pid)

    await query.answer("Ожидание чека")
    await _reply_from_callback(
        query,
        "Пожалуйста, отправьте чек об оплате (фото, PDF-файл или ссылку из приложения банка). Это необходимо для подтверждения платежа."
    )

    # Notify admins
    if settings.admin_id_set:
        for admin_id in settings.admin_id_set:
            await query.bot.send_message(
                admin_id,
                f"<b>🆕 Новая заявка на банковский перевод</b>\n"
                f"👤 Пользователь: {query.from_user.id}\n"
                f"🆔 Платеж: #{pid}\n"
                f"💰 Сумма: {payment.amount_label}\n"
                f"📝 Назначение: <code>{payment.external_id}</code>\n\n"
                f"Ожидается чек от пользователя.",
                parse_mode="HTML"
            )


@router.message(PaymentStates.waiting_for_receipt, F.photo | F.document | F.text)
async def receive_receipt(message: Message, services: Services, settings: Settings, state: FSMContext) -> None:
    if message.from_user is None:
        return

    data = await state.get_data()
    payment_id = data.get("payment_id")
    if payment_id is None:
        await message.answer("Ошибка: ID платежа не найден.")
        return

    receipt_data = None
    if message.photo:
        receipt_data = message.photo[-1].file_id
    elif message.document:
        receipt_data = message.document.file_id
    elif message.text:
        receipt_data = message.text.strip()

    if not receipt_data:
        await message.answer("Пожалуйста, отправьте фото, документ или ссылку.")
        return

    # Save to payment
    updated = await services.payments.set_receipt_file(payment_id, receipt_data)
    if not updated:
        await message.answer("Ошибка сохранения чека.")
        return

    await message.answer("Спасибо! Ваш чек принят и отправлен на проверку администратору.")

    # Notify admin with error handling
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="👍 Одобрить", callback_data=f"adm:quick_approve:{payment_id}"),
            InlineKeyboardButton(text="👎 Отклонить", callback_data=f"adm:quick_reject:{payment_id}"),
            InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_action"),
        ]
    ])

    for admin_id in settings.admin_id_set:
        try:
            if message.photo:
                await message.bot.send_photo(
                    admin_id,
                    message.photo[-1].file_id,
                    caption=f"Новая заявка на оплату! Юзер: {message.from_user.id}. Чек ниже:",
                    reply_markup=kb,
                    parse_mode="HTML"
                )
            elif message.document:
                await message.bot.send_document(
                    admin_id,
                    message.document.file_id,
                    caption=f"Новая заявка на оплату! Юзер: {message.from_user.id}. Чек ниже:",
                    reply_markup=kb,
                    parse_mode="HTML"
                )
            else:
                await message.bot.send_message(
                    admin_id,
                    f"Новая заявка на оплату! Юзер: {message.from_user.id}. Чек: {receipt_data}",
                    reply_markup=kb,
                    parse_mode="HTML"
                )
        except Exception as e:
            log.error("Failed to notify admin %s about receipt: %s", admin_id, e)

    await state.clear()





@router.message(F.text == "Статус подписки")
async def sub_status(message: Message, services: Services) -> None:
    if message.from_user is None:
        return
    try:
        sub = await services.subscriptions.get_active(message.from_user.id)
    except Exception:
        log.exception("get_active subscription")
        await message.answer("Ошибка чтения подписки.")
        return
    if sub is None:
        await message.answer("Нет активной подписки")
        return
    await message.answer(
        f"Подписка активна до {sub.expires_at.date()}\n"
        f"UUID: `{sub.vless_uuid}`",
        parse_mode="Markdown",
    )


@router.message(F.text == "Получить VPN")
async def get_vpn(message: Message, services: Services, settings: Settings) -> None:
    if message.from_user is None:
        return
    try:
        sub = await services.subscriptions.get_active(message.from_user.id)
    except Exception:
        log.exception("get_vpn subscription")
        await message.answer("Ошибка.")
        return
    if sub is None:
        await message.answer("❌ Нет активной подписки. Купите подписку в меню 'Купить подписку'.")
        return
    
    # Show installation guide
    guide_text = settings.installation_guide or (
        "🎉 Ваша подписка активна!\n\n"
        "📱 <b>Установка на мобильный (Android/iOS):</b>\n"
        "1. Android: Скачайте приложение v2rayNG\n"
        "2. iOS: Скачайте приложение Shadowrocket\n"
        "3. Скопируйте сгенерированную ссылку ниже и импортируйте её\n\n"
        "💻 <b>Установка на десктоп:</b>\n"
        "1. Windows: Скачайте v2rayN\n"
        "2. Linux: Используйте Clash или v2rayA\n"
        "3. Импортируйте конфиг или сгенерированную ссылку\n\n"
        "❓ Поддержка: @dizzzbalance"
    )
    
    try:
        await message.answer(guide_text, parse_mode="HTML")
    except Exception as e:
        log.error("Failed to send VPN guide to user_id=%s: %s", message.from_user.id, e)
        await message.answer("Ошибка при отправке гайда")
        return
    
    # Now show the VPN link
    fp = f"tg-{message.from_user.id}"
    if not await services.anti_sharing.ensure_can_register_device(message.from_user.id, fp):
        try:
            await message.answer(
                f"❌ Лимит устройств ({settings.max_devices_per_user}) достигнут. "
                "Обратитесь в поддержку."
            )
        except Exception as e:
            log.error("Failed to send device limit message: %s", e)
        return
    try:
        await services.anti_sharing.register_device(
            message.from_user.id,
            fp,
            sub.id,
            None,
        )
        await services.anti_sharing.ensure_user_session(message.from_user.id, None)
        link = await services.vpn.build_vless_reality_link_async(sub.vless_uuid)
    except Exception:
        log.exception("build link / device")
        try:
            await message.answer("Ошибка выдачи конфигурации.")
        except Exception as e:
            log.error("Failed to send error message: %s", e)
        return
    try:
        await message.answer(
            "📋 <b>Ваша ссылка VLESS Reality:</b>\n"
            f"<code>{link}</code>\n\n"
            "Скопируйте и импортируйте в VPN-клиент.",
            parse_mode="HTML",
        )
    except Exception as e:
        log.error("Failed to send VPN link to user_id=%s: %s", message.from_user.id, e)
