"""Authorized payment-provider integration (Razorpay Sandbox, RazorpayX UPI Payouts, and UPI Intent Handoff).

Strictly enforces the ₹20,000 limit, never simulates real payments, and never
handles or bypasses bank UPI PIN authentication.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

import razorpay
import requests

from app.config import (
    LIMIT_EXCEEDED_MESSAGE,
    MAX_TRANSACTION_AMOUNT_PAISE,
    Config,
)
from app.security import TransactionLimitError, ValidationError
from app.upi_utils import build_upi_uri

logger = logging.getLogger(__name__)

RAZORPAYX_BASE_URL = "https://api.razorpay.com/v1"


class PaymentProviderError(RuntimeError):
    """Raised when the payment provider rejects or fails a request."""


class PaymentGateway:
    """Wrapper around Razorpay Sandbox Orders, Webhooks, and RazorpayX UPI Payouts."""

    def __init__(self, config: type[Config] | dict[str, Any]):
        if isinstance(config, dict):
            self.key_id = str(config.get("RAZORPAY_KEY_ID", "")).strip()
            self.key_secret = str(config.get("RAZORPAY_KEY_SECRET", "")).strip()
            self.webhook_secret = str(config.get("RAZORPAY_WEBHOOK_SECRET", "")).strip()
            self.x_account_number = str(
                config.get("RAZORPAYX_ACCOUNT_NUMBER", "")
            ).strip()
            allow_live = bool(config.get("ALLOW_LIVE_PAYMENTS", False))
        else:
            self.key_id = config.RAZORPAY_KEY_ID
            self.key_secret = config.RAZORPAY_KEY_SECRET
            self.webhook_secret = config.RAZORPAY_WEBHOOK_SECRET
            self.x_account_number = config.RAZORPAYX_ACCOUNT_NUMBER
            allow_live = bool(getattr(config, "ALLOW_LIVE_PAYMENTS", False))

        if self.key_id.startswith("rzp_live_") and not allow_live:
            raise PaymentProviderError(
                "Live Razorpay keys are blocked in sandbox/demo mode. Use rzp_test_ keys."
            )

    def is_razorpay_configured(self) -> bool:
        return bool(self.key_id and self.key_secret)

    def is_razorpayx_configured(self) -> bool:
        return bool(self.is_razorpay_configured() and self.x_account_number)

    def is_test_mode(self) -> bool:
        return self.key_id.startswith("rzp_test_")

    def status_summary(self) -> dict[str, Any]:
        return {
            "razorpay_configured": self.is_razorpay_configured(),
            "razorpayx_payouts_configured": self.is_razorpayx_configured(),
            "webhook_configured": bool(self.webhook_secret),
            "sandbox_mode": self.is_test_mode() if self.is_razorpay_configured() else None,
        }

    def _client(self) -> razorpay.Client:
        if not self.is_razorpay_configured():
            raise PaymentProviderError(
                "Razorpay Sandbox credentials (RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET) are not configured."
            )
        return razorpay.Client(auth=(self.key_id, self.key_secret))

    def create_receive_order(
        self,
        tx_id: str,
        amount_paise: int,
        note: str,
        receiver_vpa: str | None = None,
        receiver_name: str | None = None,
    ) -> dict[str, Any]:
        """Create an authorized Razorpay Sandbox Order (or signed UPI Request URI if keys unset)."""
        if amount_paise <= 0:
            raise ValidationError("Amount must be greater than ₹0.")
        if amount_paise > MAX_TRANSACTION_AMOUNT_PAISE:
            raise TransactionLimitError(LIMIT_EXCEEDED_MESSAGE)

        amount_inr = (Decimal(amount_paise) / Decimal(100)).quantize(Decimal("0.01"))
        upi_uri = (
            build_upi_uri(
                vpa=receiver_vpa,
                name=receiver_name or "ChatShot",
                amount_inr=amount_inr,
                note=note or f"Pay {tx_id}",
                tr=tx_id,
            )
            if receiver_vpa
            else None
        )

        if not self.is_razorpay_configured():
            return {
                "provider": "UPI_INTENT",
                "status": "PENDING_PROVIDER",
                "order_id": None,
                "key_id": None,
                "upi_uri": upi_uri,
                "message": (
                    "UPI payment request prepared. Configure RAZORPAY_KEY_ID and "
                    "RAZORPAY_KEY_SECRET in .env to enable Razorpay Sandbox Checkout."
                ),
            }

        try:
            client = self._client()
            order = client.order.create(
                {
                    "amount": amount_paise,
                    "currency": "INR",
                    "receipt": tx_id,
                    "notes": {
                        "tx_id": tx_id,
                        "note": (note or "")[:120],
                    },
                    "payment_capture": 1,
                }
            )
            return {
                "provider": "RAZORPAY_SANDBOX",
                "status": "PENDING_PROVIDER",
                "order_id": order["id"],
                "key_id": self.key_id,  # Safe publishable key ID only
                "amount_paise": order["amount"],
                "currency": order["currency"],
                "upi_uri": upi_uri,
                "message": "Razorpay Sandbox order created. Complete payment in Razorpay Checkout.",
            }
        except Exception as exc:
            logger.exception("Razorpay order creation failed")
            raise PaymentProviderError(f"Razorpay order creation failed: {exc}") from exc

    def verify_receive_payment(
        self,
        razorpay_order_id: str,
        razorpay_payment_id: str,
        razorpay_signature: str,
    ) -> dict[str, Any]:
        """Cryptographically verify a Razorpay Checkout payment and fetch sender details."""
        client = self._client()
        try:
            client.utility.verify_payment_signature(
                {
                    "razorpay_order_id": razorpay_order_id,
                    "razorpay_payment_id": razorpay_payment_id,
                    "razorpay_signature": razorpay_signature,
                }
            )
        except Exception as exc:
            raise PaymentProviderError(
                f"Payment signature verification failed: {exc}"
            ) from exc

        try:
            payment = client.payment.fetch(razorpay_payment_id)
        except Exception as exc:
            raise PaymentProviderError(
                f"Unable to fetch verified payment from Razorpay: {exc}"
            ) from exc

        rzp_status = str(payment.get("status", "")).lower()
        mapped_status = (
            "SUCCESS"
            if rzp_status in {"captured", "authorized"}
            else "FAILED"
            if rzp_status == "failed"
            else "PROCESSING"
        )
        sender_vpa = payment.get("vpa") or ""
        sender_email = payment.get("email") or ""
        sender_contact = payment.get("contact") or ""
        sender_label = sender_vpa or sender_email or sender_contact or "Verified UPI Payer"

        return {
            "verified": True,
            "status": mapped_status,
            "provider_status": rzp_status,
            "provider_payment_id": payment.get("id"),
            "provider_order_id": payment.get("order_id"),
            "amount_paise": int(payment.get("amount", 0)),
            "method": payment.get("method", "upi"),
            "sender_vpa": sender_vpa,
            "sender_name": sender_label,
            "error_description": payment.get("error_description") or "",
        }

    def verify_webhook_signature(self, raw_body: str, signature: str) -> bool:
        """Verify X-Razorpay-Signature HMAC-SHA256 on incoming webhook events."""
        if not self.webhook_secret or not signature:
            return False
        client = razorpay.Client(auth=(self.key_id or "webhook", self.key_secret or "webhook"))
        try:
            client.utility.verify_webhook_signature(
                raw_body, signature, self.webhook_secret
            )
            return True
        except Exception:
            return False

    def execute_upi_send(
        self,
        tx_id: str,
        idempotency_key: str,
        recipient_name: str,
        recipient_vpa: str,
        amount_paise: int,
        note: str,
        sender_user: dict[str, Any],
    ) -> dict[str, Any]:
        """Submit an authorized UPI payout via RazorpayX Sandbox, or return a UPI PSP Intent URI.

        NEVER simulates a fake success and NEVER handles bank UPI PINs.
        """
        if amount_paise <= 0:
            raise ValidationError("Amount must be greater than ₹0.")
        if amount_paise > MAX_TRANSACTION_AMOUNT_PAISE:
            raise TransactionLimitError(LIMIT_EXCEEDED_MESSAGE)

        amount_inr = (Decimal(amount_paise) / Decimal(100)).quantize(Decimal("0.01"))
        upi_uri = build_upi_uri(
            vpa=recipient_vpa,
            name=recipient_name or recipient_vpa,
            amount_inr=amount_inr,
            note=note or f"Payment {tx_id}",
            tr=tx_id,
        )

        if not self.is_razorpayx_configured():
            return {
                "provider": "UPI_INTENT",
                "status": "PENDING_PROVIDER",
                "provider_payout_id": None,
                "upi_uri": upi_uri,
                "status_reason": (
                    "Prepared signed UPI Intent URI. Open in your authorized UPI app "
                    "to enter your UPI PIN, or configure RazorpayX Sandbox credentials "
                    "(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, RAZORPAYX_ACCOUNT_NUMBER)."
                ),
            }

        auth = (self.key_id, self.key_secret)
        try:
            # 1. Create Contact in RazorpayX Sandbox
            contact_resp = requests.post(
                f"{RAZORPAYX_BASE_URL}/contacts",
                auth=auth,
                json={
                    "name": (recipient_name or recipient_vpa)[:50],
                    "type": "vendor",
                    "reference_id": f"user_{sender_user['id']}_{recipient_vpa[:24]}",
                },
                timeout=15,
            )
            contact_resp.raise_for_status()
            contact_id = contact_resp.json()["id"]

            # 2. Create VPA Fund Account
            fa_resp = requests.post(
                f"{RAZORPAYX_BASE_URL}/fund_accounts",
                auth=auth,
                json={
                    "contact_id": contact_id,
                    "account_type": "vpa",
                    "vpa": {"address": recipient_vpa},
                },
                timeout=15,
            )
            fa_resp.raise_for_status()
            fund_account_id = fa_resp.json()["id"]

            # 3. Create Idempotent UPI Payout
            payout_resp = requests.post(
                f"{RAZORPAYX_BASE_URL}/payouts",
                auth=auth,
                headers={"X-Payout-Idempotency": idempotency_key[:36]},
                json={
                    "account_number": self.x_account_number,
                    "fund_account_id": fund_account_id,
                    "amount": amount_paise,
                    "currency": "INR",
                    "mode": "UPI",
                    "purpose": "payout",
                    "queue_if_low_balance": False,
                    "reference_id": tx_id,
                    "narration": (note or f"AI Pay {tx_id}")[:30],
                },
                timeout=20,
            )
            payout_data = payout_resp.json()
            if not payout_resp.ok:
                err_desc = (
                    payout_data.get("error", {}).get("description")
                    or payout_resp.text
                )
                return {
                    "provider": "RAZORPAYX_SANDBOX",
                    "status": "FAILED",
                    "provider_payout_id": None,
                    "upi_uri": upi_uri,
                    "status_reason": f"Provider rejected payout: {err_desc}",
                }

            rzp_status = str(payout_data.get("status", "processing")).lower()
            if rzp_status == "processed":
                mapped = "SUCCESS"
            elif rzp_status in {"rejected", "cancelled", "reversed", "failed"}:
                mapped = "FAILED"
            else:
                mapped = "PROCESSING"

            return {
                "provider": "RAZORPAYX_SANDBOX",
                "status": mapped,
                "provider_payout_id": payout_data.get("id"),
                "upi_uri": upi_uri,
                "status_reason": f"RazorpayX Sandbox payout status: {rzp_status}",
            }
        except requests.RequestException as exc:
            logger.exception("RazorpayX payout network/API error")
            raise PaymentProviderError(f"RazorpayX payout error: {exc}") from exc
