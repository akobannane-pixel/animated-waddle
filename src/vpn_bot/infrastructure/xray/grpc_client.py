"""Async gRPC client for Xray HandlerService (AlterInbound) with retries."""

from __future__ import annotations

import logging

import grpc
from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from vpn_bot.config.settings import Settings
from vpn_bot.infrastructure.xray.wire_proto import (
    encode_alter_inbound_add_user,
    encode_alter_inbound_remove_user,
)

log = logging.getLogger(__name__)

# gRPC path for HandlerService.AlterInbound
ALTER_INBOUND_PATH = "/xray.app.proxyman.command.HandlerService/AlterInbound"


class XrayHandlerClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._channel: grpc.aio.Channel | None = None

    async def _ensure_channel(self) -> grpc.aio.Channel:
        if self._channel is None:
            opts = [
                ("grpc.keepalive_time_ms", 30_000),
                ("grpc.keepalive_timeout_ms", 10_000),
            ]
            if self._settings.xray_grpc_use_tls:
                creds = grpc.ssl_channel_credentials()
                self._channel = grpc.aio.secure_channel(
                    self._settings.xray_grpc_target,
                    creds,
                    options=opts,
                )
            else:
                self._channel = grpc.aio.insecure_channel(
                    self._settings.xray_grpc_target,
                    options=opts,
                )
        return self._channel

    async def close(self) -> None:
        if self._channel is not None:
            await self._channel.close()
            self._channel = None

    async def _call_alter_inbound(self, body: bytes) -> None:
        if self._settings.xray_disabled:
            log.warning("XRAY_DISABLED: skip AlterInbound (%s bytes)", len(body))
            return
        ch = await self._ensure_channel()
        method = ch.unary_unary(
            ALTER_INBOUND_PATH,
            request_serializer=lambda b: b,
            response_deserializer=lambda b: b,
        )
        await method(body)

    async def add_vless_user(self, vless_uuid: str, xray_email: str) -> None:
        """Registers VLESS user on inbound (uuid in account, email for removal)."""

        body = encode_alter_inbound_add_user(
            inbound_tag=self._settings.xray_inbound_tag,
            level=0,
            email=xray_email,
            vless_uuid=vless_uuid,
            flow=self._settings.vpn_flow or "",
        )

        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(self._settings.grpc_retry_attempts),
            wait=wait_exponential(
                multiplier=1,
                min=self._settings.grpc_retry_wait_min,
                max=self._settings.grpc_retry_wait_max,
            ),
            retry=retry_if_exception_type((grpc.aio.AioRpcError, OSError)),
            reraise=True,
        ):
            with attempt:
                await self._call_alter_inbound(body)

    async def remove_vless_user(self, xray_email: str) -> None:
        body = encode_alter_inbound_remove_user(
            inbound_tag=self._settings.xray_inbound_tag,
            email=xray_email,
        )
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(self._settings.grpc_retry_attempts),
            wait=wait_exponential(
                multiplier=1,
                min=self._settings.grpc_retry_wait_min,
                max=self._settings.grpc_retry_wait_max,
            ),
            retry=retry_if_exception_type((grpc.aio.AioRpcError, OSError)),
            reraise=True,
        ):
            with attempt:
                await self._call_alter_inbound(body)
