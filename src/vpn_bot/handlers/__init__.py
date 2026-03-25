from aiogram import Router

from vpn_bot.handlers import admin, common, subscription


def setup_routers() -> Router:
    root = Router()
    root.include_router(common.router)
    root.include_router(subscription.router)
    root.include_router(admin.router)
    return root
