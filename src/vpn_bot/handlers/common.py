"""Entry, static pages."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from vpn_bot.config.settings import Settings
from vpn_bot.di.wiring import Services
from vpn_bot.keyboards.reply import main_menu_keyboard, admin_menu_keyboard

log = logging.getLogger(__name__)

router = Router(name="common")


def _is_admin(user_id: int, settings: Settings) -> bool:
    return user_id in settings.admin_id_set


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    services: Services,
    settings: Settings,
) -> None:
    log.info("Received /start from user %s", message.from_user.id if message.from_user else None)
    if message.from_user is None:
        log.warning("Message from_user is None")
        return
    log.info("Processing /start for user %s", message.from_user.id)
    try:
        await services.users.touch_user(
            message.from_user.id,
            message.from_user.username,
            message.from_user.first_name,
            message.from_user.language_code,
        )
        log.info("touch_user successful for user %s", message.from_user.id)
    except Exception:
        log.exception("touch_user on /start")
        await message.answer("Временная ошибка. Попробуйте позже.")
        return
    log.info("Sending answer to user %s", message.from_user.id)
    
    # Check if admin
    is_admin = _is_admin(message.from_user.id, settings)
    keyboard = admin_menu_keyboard() if is_admin else main_menu_keyboard()
    
    await message.answer(
        "Добро пожаловать в VPN-бот.\n"
        f"Тариф: {settings.subscription_days} дней — {settings.subscription_price_label}.\n"
        "Выберите действие в меню ниже.",
        reply_markup=keyboard,
    )
    log.info("Answer sent to user %s", message.from_user.id)


@router.message(F.text == "📋 Pending платежи (/pending)")
async def admin_pending_button(message: Message, settings: Settings) -> None:
    if message.from_user is None or not _is_admin(message.from_user.id, settings):
        await message.answer("Команда только для администратора.")
        return
    await message.answer("Выполняю команду /pending...")
    # Используем встроенную команду /pending
    # Пользователь может также вводить /pending напрямую


@router.message(F.text == "Закрыть меню админа")
async def close_admin_menu(message: Message) -> None:
    await message.answer(
        "Меню закрыто. Вернитесь в основное меню с помощью /start",
        reply_markup=main_menu_keyboard(),
    )


@router.message(F.text == "Поддержка")
async def support(message: Message) -> None:
    await message.answer(
        "Напишите администратору \n"

        "Telegram: @dizzzbalance  \n"
        "Email: shokoladka0smachniy777@mail.ru \n"

    
        "Можете задавать вопросы и предлагать свои услуги, которые могут помочь в развитии.\n"
        "Опишите проблему и приложите скриншот клиента, если есть.",
    )


@router.message(F.text == "Правила")
async def rules(message: Message, settings: Settings) -> None:
    await message.answer(
        "Правила:\n"
        "• Один аккаунт — личное использование.\n"
        f"• До {settings.max_devices_per_user} устройств (учёт устройств в разработке).\n"
        "• Запрещена перепродажа и массовый шаринг трафика.\n"
        "• Возврат — по согласованию с поддержкой, если услуга не оказана.\n"
    )
