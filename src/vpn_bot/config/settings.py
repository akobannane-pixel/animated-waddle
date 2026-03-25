"""Application configuration (env + .env)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import FrozenSet

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _discover_env_files() -> tuple[str, ...]:
    """
    Locate `.env` even when the process cwd is not the project root.

    Walks up from this file (vpn_bot/config/ → … → repo root). Falls back to cwd, then `.env` by name.
    """
    cur = Path(__file__).resolve().parent
    for _ in range(10):
        candidate = cur / ".env"
        if candidate.is_file():
            return (str(candidate),)
        parent = cur.parent
        if parent == cur:
            break
        cur = parent
    cwd_env = Path.cwd() / ".env"
    if cwd_env.is_file():
        return (str(cwd_env),)
    return (".env",)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_discover_env_files(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bot_token: str = Field(..., alias="BOT_TOKEN")
    # HTTP(S) proxy for Telegram API if api.telegram.org is unreachable (e.g. http://127.0.0.1:7890).
    telegram_proxy: str | None = Field(default=None, alias="TELEGRAM_PROXY")
    # Пробуй true при сбросе соединения (10054), если IPv6/mixed даёт сбой.
    telegram_ipv4_only: bool = Field(default=False, alias="TELEGRAM_IPV4_ONLY")
    admin_ids: str = Field(default="", alias="ADMIN_IDS")

    database_url: str = Field(
        default="sqlite+aiosqlite:///./data/bot.db",
        alias="DATABASE_URL",
    )

    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")

    xray_grpc_target: str = Field(default="127.0.0.1:10085", alias="XRAY_GRPC_TARGET")
    xray_grpc_use_tls: bool = Field(default=False, alias="XRAY_GRPC_USE_TLS")
    xray_inbound_tag: str = Field(default="vless-reality", alias="XRAY_INBOUND_TAG")
    xray_executable_path: str = Field(default="", alias="XRAY_EXECUTABLE_PATH")
    server_address: str = Field(default="", alias="SERVER_ADDRESS")
    # If true, Xray gRPC calls are skipped (local dev without core).
    xray_disabled: bool = Field(default=False, alias="XRAY_DISABLED")

    vpn_public_host: str = Field(default="127.0.0.1", alias="VPN_PUBLIC_HOST")
    vpn_public_port: int = Field(default=443, alias="VPN_PUBLIC_PORT")
    vpn_sni: str = Field(default="www.microsoft.com", alias="VPN_SNI")
    vpn_reality_public_key: str = Field(default="REPLACE_ME", alias="VPN_REALITY_PUBLIC_KEY")
    vpn_reality_private_key: str = Field(default="", alias="VPN_REALITY_PRIVATE_KEY")
    vpn_reality_short_id: str = Field(default="0123456789abcdef", alias="VPN_REALITY_SHORT_ID")
    vpn_fingerprint: str = Field(default="chrome", alias="VPN_FINGERPRINT")
    vpn_flow: str = Field(default="xtls-rprx-vision", alias="VPN_FLOW")
    vpn_link_name: str = Field(default="MenonVPN", alias="VPN_LINK_NAME")

    subscription_days: int = Field(default=30, alias="SUBSCRIPTION_DAYS")
    subscription_price: int = Field(default=200, alias="SUBSCRIPTION_PRICE")
    subscription_promo_price: int = Field(default=149, alias="SUBSCRIPTION_PROMO_PRICE")
    subscription_price_label: str = Field(default="200 RUB", alias="SUBSCRIPTION_PRICE_LABEL")
    promo_end_date: str = Field(default="2026-06-01", alias="PROMO_END_DATE")
    max_devices_per_user: int = Field(default=2, ge=1, le=10, alias="MAX_DEVICES_PER_USER")

    bank_account_recipient: str = Field(default="Раффи М", alias="BANK_ACCOUNT_RECIPIENT")
    bank_name: str = Field(default="T-Bank", alias="BANK_NAME")

    payment_stub_auto_approve: bool = Field(
        default=False,
        alias="PAYMENT_STUB_AUTO_APPROVE",
    )
    cryptobot_api_token: str = Field(default="", alias="CRYPTOBOT_TOKEN")
    sbp_recipient_hint: str = Field(default="", alias="SBP_RECIPIENT_HINT")

    bank_card: str = Field(default="", alias="BANK_CARD")
    support_username: str = Field(default="", alias="SUPPORT_USERNAME")
    payment_instructions: str = Field(default="", alias="PAYMENT_INSTRUCTIONS")
    installation_guide: str = Field(default="🎉 Спасибо за оплату!<br><br>Ваша подписка активирована.<br><br>📱 Установка на мобильный (Android/iOS):<br>1. Скачайте приложение v2rayNG (Android) или Shadowrocket (iOS)<br>2. Используйте конфиг или отсканируйте QR-код<br><br>💻 Установка на десктоп:<br>1. Скачайте v2rayN (Windows) или Clash (Linux)<br>2. Импортируйте конфиг<br><br>❓ Поддержка: @dizzzbalance", alias="INSTALLATION_GUIDE")

    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    grpc_retry_attempts: int = Field(default=5, alias="GRPC_RETRY_ATTEMPTS")
    grpc_retry_wait_min: float = Field(default=0.5, alias="GRPC_RETRY_WAIT_MIN")
    grpc_retry_wait_max: float = Field(default=8.0, alias="GRPC_RETRY_WAIT_MAX")

    @field_validator("telegram_ipv4_only", mode="before")
    @classmethod
    def _bool_from_env(cls, v: object) -> bool:
        if v is None or v == "":
            return False
        if isinstance(v, bool):
            return v
        s = str(v).strip().lower()
        if s in ("0", "false", "no", "off"):
            return False
        return s in ("1", "true", "yes", "on")

    @field_validator("telegram_proxy", mode="before")
    @classmethod
    def _empty_proxy_to_none(cls, v: object) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        return s or None

    @field_validator("admin_ids", mode="before")
    @classmethod
    def _strip_admins(cls, v: object) -> str:
        if v is None:
            return ""
        return str(v).strip()

    @property
    def admin_id_set(self) -> FrozenSet[int]:
        if not self.admin_ids:
            return frozenset()
        parts = [p.strip() for p in self.admin_ids.split(",") if p.strip()]
        return frozenset(int(x) for x in parts)

    @property
    def promo_end_date_obj(self) -> "datetime.date":
        from datetime import date

        try:
            return date.fromisoformat(self.promo_end_date)
        except Exception:
            return date(2026, 6, 1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
