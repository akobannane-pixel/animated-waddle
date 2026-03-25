"""Wires repositories into services (per-request session)."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.config.settings import Settings
from vpn_bot.infrastructure.xray.grpc_client import XrayHandlerClient
from vpn_bot.infrastructure.xray.xray_utils import XrayUtils
from vpn_bot.services.anti_sharing_service import AntiSharingService
from vpn_bot.services.payment_service import PaymentService
from vpn_bot.services.subscription_service import SubscriptionService
from vpn_bot.services.user_service import UserService
from vpn_bot.services.vpn_service import VpnService


@dataclass(slots=True)
class Services:
    users: UserService
    subscriptions: SubscriptionService
    payments: PaymentService
    vpn: VpnService
    anti_sharing: AntiSharingService
    xray_utils: XrayUtils


def build_services(session: AsyncSession, settings: Settings) -> Services:
    subs = SubscriptionService(session, settings)
    return Services(
        users=UserService(session),
        subscriptions=subs,
        payments=PaymentService(session, settings, subs),
        vpn=VpnService(settings),
        anti_sharing=AntiSharingService(session, settings),
        xray_utils=XrayUtils(settings),
    )
