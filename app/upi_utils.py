"""UPI VPA validation, UPI QR URI parsing/building, and QR image generation."""

from __future__ import annotations

import base64
import io
import re
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlparse

import qrcode

from app.config import LIMIT_EXCEEDED_MESSAGE, MAX_TRANSACTION_AMOUNT_INR
from app.security import TransactionLimitError, ValidationError, parse_and_validate_amount

UPI_VPA_RE = re.compile(r"^[a-zA-Z0-9._-]{2,64}@[a-zA-Z0-9.-]{2,64}$")


def validate_upi_vpa(vpa: str) -> str:
    """Validate and normalize a UPI Virtual Payment Address (e.g., name@bank)."""
    cleaned = (vpa or "").strip()
    if not UPI_VPA_RE.match(cleaned):
        raise ValidationError(
            "Invalid UPI ID format. Expected format like username@bank."
        )
    return cleaned


def build_upi_uri(
    vpa: str,
    name: str,
    amount_inr: Decimal | str | None = None,
    note: str | None = None,
    tr: str | None = None,
) -> str:
    """Build a compliant NPCI `upi://pay` URI without executing any payment."""
    valid_vpa = validate_upi_vpa(vpa)
    params: dict[str, str] = {
        "pa": valid_vpa,
        "pn": (name or valid_vpa).strip()[:80],
        "cu": "INR",
    }
    if amount_inr is not None and str(amount_inr).strip() != "":
        parsed_inr, _ = parse_and_validate_amount(amount_inr)
        params["am"] = f"{parsed_inr:.2f}"
    if note:
        params["tn"] = note.strip()[:80]
    if tr:
        params["tr"] = tr.strip()[:35]

    return "upi://pay?" + urlencode(params, quote_via=quote)


def parse_upi_qr(raw_payload: str) -> dict[str, Any]:
    """Parse and validate a scanned UPI QR payload.

    Never executes a payment; returns parsed recipient details and limit status
    so the user can review and explicitly confirm.
    """
    text = (raw_payload or "").strip()
    if not text:
        raise ValidationError("QR payload is empty.")

    parsed = urlparse(text)
    if parsed.scheme.lower() != "upi" or parsed.netloc.lower() != "pay":
        raise ValidationError(
            "Unsupported QR code. Please scan a valid UPI QR (upi://pay?...)."
        )

    qs = parse_qs(parsed.query, keep_blank_values=False)
    pa = (qs.get("pa") or [""])[0].strip()
    if not pa:
        raise ValidationError("QR code is missing recipient UPI ID (pa).")
    valid_vpa = validate_upi_vpa(pa)

    pn = (qs.get("pn") or [valid_vpa])[0].strip()
    cu = (qs.get("cu") or ["INR"])[0].strip().upper()
    if cu != "INR":
        raise ValidationError(f"Unsupported currency '{cu}'. Only INR is supported.")

    tn = (qs.get("tn") or [""])[0].strip()
    tr = (qs.get("tr") or [""])[0].strip()
    mc = (qs.get("mc") or [""])[0].strip()

    raw_am = (qs.get("am") or [""])[0].strip()
    amount_inr: str | None = None
    amount_paise: int | None = None
    limit_exceeded = False
    warning: str | None = None

    if raw_am:
        try:
            dec_am, paise = parse_and_validate_amount(raw_am)
            amount_inr = f"{dec_am:.2f}"
            amount_paise = paise
        except TransactionLimitError:
            limit_exceeded = True
            warning = LIMIT_EXCEEDED_MESSAGE
            amount_inr = raw_am
        except ValidationError as exc:
            raise ValidationError(f"Invalid amount in QR code: {exc}") from exc

    return {
        "valid": True,
        "upi_uri": text,
        "recipient_vpa": valid_vpa,
        "recipient_name": pn,
        "amount_inr": amount_inr,
        "amount_paise": amount_paise,
        "currency": "INR",
        "note": tn,
        "reference_id": tr,
        "merchant_code": mc,
        "limit_exceeded": limit_exceeded,
        "warning": warning,
        "max_limit_inr": f"{MAX_TRANSACTION_AMOUNT_INR:.2f}",
    }


def generate_qr_data_url(payload: str) -> str:
    """Render a QR code PNG and return it as a base64 data URL."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=3,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f172a", back_color="#ffffff")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"
