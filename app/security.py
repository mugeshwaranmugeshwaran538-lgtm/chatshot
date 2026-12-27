"""Security utilities: auth, app PIN, CSRF, amount limits, and UPI-PIN boundary guards."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import wraps
from typing import Any, Callable

from flask import current_app, g, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from app.config import LIMIT_EXCEEDED_MESSAGE, MAX_TRANSACTION_AMOUNT_INR
from app.db import get_db

FORBIDDEN_UPI_PIN_KEYS = frozenset(
    {"upi_pin", "upipin", "mpin", "bank_pin", "atm_pin", "upiPin"}
)
APP_PIN_RE = re.compile(r"^\d{4,6}$")


class TransactionLimitError(ValueError):
    """Raised when a transaction exceeds the ₹20,000 per-transaction limit."""


class ValidationError(ValueError):
    """Raised on invalid user input."""


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def parse_iso(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp safely."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def hash_password(password: str) -> str:
    """Hash a user password using Werkzeug's salted PBKDF2/scrypt."""
    return generate_password_hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a password against its stored hash."""
    if not password_hash or not password:
        return False
    return check_password_hash(password_hash, password)


def validate_app_pin_format(pin: str) -> str:
    """Validate that an app lock PIN is 4 to 6 numeric digits."""
    cleaned = (pin or "").strip()
    if not APP_PIN_RE.match(cleaned):
        raise ValidationError("App PIN must be 4 to 6 numeric digits.")
    return cleaned


def hash_app_pin(pin: str) -> str:
    """Hash the local app unlock PIN (never used for bank UPI PINs)."""
    cleaned = validate_app_pin_format(pin)
    return generate_password_hash(cleaned)


def verify_app_pin(pin_hash: str | None, pin: str) -> bool:
    """Verify the local app unlock PIN."""
    if not pin_hash or not pin:
        return False
    return check_password_hash(pin_hash, pin.strip())


def hash_token(token: str) -> str:
    """Return SHA-256 hex digest of an ephemeral confirmation token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_token(expected_hash: str, token: str) -> bool:
    """Constant-time verification of an ephemeral confirmation token."""
    if not expected_hash or not token:
        return False
    actual_hash = hash_token(token)
    return hmac.compare_digest(expected_hash, actual_hash)


def reject_upi_pin_fields(payload: dict[str, Any] | None) -> None:
    """Enforce that bank UPI PINs are never sent to or stored by this application."""
    if not isinstance(payload, dict):
        return
    lowered = {str(k).lower() for k in payload.keys()}
    forbidden = lowered.intersection({k.lower() for k in FORBIDDEN_UPI_PIN_KEYS})
    if forbidden:
        raise ValidationError(
            "UPI PINs must never be submitted to or stored by this app. "
            "Complete UPI PIN entry only inside your authorized UPI/PSP app."
        )


def parse_and_validate_amount(raw_amount: Any) -> tuple[Decimal, int]:
    """Validate INR amount and strictly enforce the ₹20,000 transaction limit.

    Returns:
        (amount_inr, amount_paise)
    """
    if raw_amount is None or str(raw_amount).strip() == "":
        raise ValidationError("Transaction amount is required.")
    try:
        amount_inr = Decimal(str(raw_amount).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError("Invalid transaction amount format.") from exc

    if not amount_inr.is_finite():
        raise ValidationError("Transaction amount must be a finite number.")
    if amount_inr <= Decimal("0"):
        raise ValidationError("Transaction amount must be greater than ₹0.")
    if amount_inr.as_tuple().exponent < -2:
        raise ValidationError("Amount can have at most 2 decimal places.")
    if amount_inr > MAX_TRANSACTION_AMOUNT_INR:
        raise TransactionLimitError(LIMIT_EXCEEDED_MESSAGE)

    amount_inr = amount_inr.quantize(Decimal("0.01"))
    amount_paise = int((amount_inr * 100).to_integral_value())
    return amount_inr, amount_paise


def format_inr_from_paise(amount_paise: int) -> str:
    """Format integer paise into INR decimal string, e.g. '500.00'."""
    inr = (Decimal(amount_paise) / Decimal(100)).quantize(Decimal("0.01"))
    return f"{inr:.2f}"


def ensure_csrf_token() -> str:
    """Get or create a per-session CSRF token."""
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def verify_csrf_request() -> bool:
    """Verify X-CSRF-Token header matches session CSRF token."""
    expected = session.get("csrf_token")
    provided = request.headers.get("X-CSRF-Token", "")
    if not expected or not provided:
        return False
    return hmac.compare_digest(expected, provided)


def is_locked_out(locked_until_iso: str | None) -> tuple[bool, int]:
    """Check if an account or PIN is currently locked out."""
    dt = parse_iso(locked_until_iso)
    if not dt:
        return False, 0
    now = datetime.now(timezone.utc)
    if dt > now:
        remaining = int((dt - now).total_seconds()) + 1
        return True, remaining
    return False, 0


def compute_lockout_timestamp(minutes: int) -> str:
    """Return ISO-8601 UTC timestamp `minutes` from now."""
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


def serialize_user(row: Any) -> dict[str, Any]:
    """Return safe public profile fields only — never expose password or PIN hashes."""
    return {
        "id": row["id"],
        "username": row["username"],
        "full_name": row["full_name"],
        "email": row["email"] or "",
        "upi_vpa": row["upi_vpa"] or "",
        "has_app_pin": bool(row["app_pin_hash"]),
        "preferred_language": row["preferred_language"] or "en",
        "created_at": row["created_at"],
    }


def login_required(view_fn: Callable[..., Any]) -> Callable[..., Any]:
    """Require authenticated user session and valid CSRF token on mutating requests."""

    @wraps(view_fn)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        user_id = session.get("user_id")
        if not user_id:
            return jsonify({"error": "Authentication required."}), 401

        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if not verify_csrf_request():
                return jsonify({"error": "Invalid or missing CSRF token."}), 403

        db = get_db()
        user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if user is None:
            session.clear()
            return jsonify({"error": "Session is invalid. Please sign in again."}), 401

        g.current_user = user
        return view_fn(*args, **kwargs)

    return wrapped
