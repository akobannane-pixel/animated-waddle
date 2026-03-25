"""CryptoBot API client: create invoices + check status."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import aiohttp

log = logging.getLogger(__name__)


@dataclass
class CryptoBotInvoice:
    invoice_id: str
    pay_url: str
    amount: float
    currency: str


class CryptoBotPaymentGateway:
    API_URL = "https://pay.crypt.bot/api"

    def __init__(self, api_token: str) -> None:
        self._api_token = api_token or ""

    async def _request(self, method: str, path: str, json: dict | None = None) -> dict:
        if not self._api_token:
            raise RuntimeError("CRYPTOBOT_API_TOKEN is not configured")
        headers = {
            "Authorization": f"Bearer {self._api_token}",
            "Content-Type": "application/json",
        }
        url = f"{self.API_URL}/{path.lstrip('/') }"
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
            async with session.request(method, url, headers=headers, json=json) as resp:
                text = await resp.text()
                if resp.status != 200:
                    log.error("CryptoBot %s %s returned %s: %s", method, url, resp.status, text)
                    raise RuntimeError("CryptoBot API error")
                payload = await resp.json()
                if not payload.get("ok"):
                    log.error("CryptoBot API payload error: %s", payload)
                    raise RuntimeError("CryptoBot API error")
                return payload["result"]

    async def create_invoice(self, user_id: int, amount: int, description: str) -> CryptoBotInvoice:
        payload = {
            "amount": amount,
            "asset": "RUB",
            "comment": f"VPN {user_id} {description}",
            "payload": str(user_id),
        }
        result = await self._request("POST", "createInvoice", json=payload)
        invoice_id = result.get("id") or result.get("invoiceId")
        pay_url = result.get("payUrl") or result.get("url")
        if not invoice_id or not pay_url:
            raise RuntimeError("Invalid CryptoBot API response")
        return CryptoBotInvoice(invoice_id=invoice_id, pay_url=pay_url, amount=amount, currency="RUB")

    async def check_invoice(self, invoice_id: str) -> str:
        result = await self._request("GET", f"getInvoice?id={invoice_id}")
        status = result.get("status")
        if status is None:
            raise RuntimeError("Invalid CryptoBot invoice status")
        return status
