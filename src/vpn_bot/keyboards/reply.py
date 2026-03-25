"""Reply keyboards (MVP)."""

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Купить подписку")],
            [KeyboardButton(text="Статус подписки"), KeyboardButton(text="Получить VPN")],
            [KeyboardButton(text="Поддержка"), KeyboardButton(text="Правила")],
        ],
        resize_keyboard=True,
    )
