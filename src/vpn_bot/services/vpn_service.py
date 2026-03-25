"""VLESS Reality deep link builder."""

from __future__ import annotations

import logging
from urllib.parse import quote

import aiohttp

from vpn_bot.config.settings import Settings

log = logging.getLogger(__name__)


class VpnService:
    def __init__(self, settings: Settings) -> None:
        self._s = settings

    async def _get_external_ip(self) -> str:
        """Get external IP via ifconfig.me or fallback."""
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
                async with session.get("https://ifconfig.me/ip") as resp:
                    if resp.status == 200:
                        return (await resp.text()).strip()
        except Exception:
            log.warning("Failed to get external IP from ifconfig.me")
        return "127.0.0.1"  # fallback

    async def _get_server_address(self) -> str:
        """Determine server address: static or auto-detected."""
        if self._s.server_address:
            return self._s.server_address
        return await self._get_external_ip()

    def build_vless_reality_link(self, uuid: str) -> str:
        """
        Export link for clients (v2rayN, Nekobox, etc.).
        Params follow common Reality templates; tune under your inbound.
        """
        host = self._s.vpn_public_host
        port = self._s.vpn_public_port
        name = quote(self._s.vpn_link_name, safe="")
        flow = self._s.vpn_flow
        sni = quote(self._s.vpn_sni, safe="")
        fp = quote(self._s.vpn_fingerprint, safe="")
        pbk = quote(self._s.vpn_reality_public_key, safe="")
        sid = quote(self._s.vpn_reality_short_id, safe="")
        q = (
            "encryption=none"
            f"&flow={quote(flow, safe='')}"
            "&security=reality"
            f"&sni={sni}"
            f"&fp={fp}"
            f"&pbk={pbk}"
            f"&sid={sid}"
            "&type=tcp"
            "&headerType=none"
        )
        return f"vless://{uuid}@{host}:{port}?{q}#{name}"

    async def build_vless_reality_link_async(self, uuid: str) -> str:
        """Async version with dynamic server address."""
        host = await self._get_server_address()
        port = self._s.vpn_public_port
        name = quote(self._s.vpn_link_name, safe="")
        flow = self._s.vpn_flow
        sni = quote(self._s.vpn_sni, safe="")
        fp = quote(self._s.vpn_fingerprint, safe="")
        pbk = quote(self._s.vpn_reality_public_key, safe="")
        sid = quote(self._s.vpn_reality_short_id, safe="")
        q = (
            "encryption=none"
            f"&flow={quote(flow, safe='')}"
            "&security=reality"
            f"&sni={sni}"
            f"&fp={fp}"
            f"&pbk={pbk}"
            f"&sid={sid}"
            "&type=tcp"
            "&headerType=none"
        )
        return f"vless://{uuid}@{host}:{port}?{q}#{name}"

