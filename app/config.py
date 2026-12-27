"""Application configuration for ChatShot."""

from __future__ import annotations

import os
import secrets
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

MAX_TRANSACTION_AMOUNT_INR = Decimal("20000.00")
MAX_TRANSACTION_AMOUNT_PAISE = 2_000_000
MAX_DAILY_AMOUNT_PAISE = 5_000_000  # ₹50,000/day safety cap
LIMIT_EXCEEDED_MESSAGE = "Maximum transaction limit is ₹20,000."

SUPPORTED_LANGUAGES = {
    "en": {"label": "English", "speech_locale": "en-IN"},
    "ta": {"label": "தமிழ் (Tamil)", "speech_locale": "ta-IN"},
    "hi": {"label": "हिन्दी (Hindi)", "speech_locale": "hi-IN"},
    "te": {"label": "తెలుగు (Telugu)", "speech_locale": "te-IN"},
    "ml": {"label": "മലയാളം (Malayalam)", "speech_locale": "ml-IN"},
    "kn": {"label": "ಕನ್ನಡ (Kannada)", "speech_locale": "kn-IN"},
}


def _is_vercel() -> bool:
    return bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))


def _resolve_secret_key() -> str:
    env_key = os.getenv("SECRET_KEY", "").strip()
    if env_key and env_key != "replace-with-a-64-char-random-hex-secret":
        return env_key
    data_dir = Path("/tmp/chatshot_data") if _is_vercel() else (BASE_DIR / "data")
    data_dir.mkdir(parents=True, exist_ok=True)
    key_file = data_dir / ".flask_secret_key"
    if key_file.exists():
        stored = key_file.read_text(encoding="utf-8").strip()
        if stored:
            return stored
    generated = secrets.token_hex(32)
    key_file.write_text(generated, encoding="utf-8")
    return generated


class Config:
    """Central Flask and payment-agent configuration."""

    APP_NAME = "ChatShot"
    SECRET_KEY = _resolve_secret_key()
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = int(os.getenv("PORT", "5000"))

    DATABASE_PATH = (
        os.getenv("DATABASE_PATH", "/tmp/chatshot_data/payment_agent.db")
        if _is_vercel()
        else str((BASE_DIR / os.getenv("DATABASE_PATH", "data/payment_agent.db")).resolve())
    )

    # Cookie & CSRF security settings
    TEMPLATES_AUTO_RELOAD = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("FLASK_ENV") == "production"
    PERMANENT_SESSION_LIFETIME = 3600  # 1 hour

    # OpenAI Assistant settings
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
    OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()

    # Razorpay Sandbox / Authorized Payment Integration
    RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "").strip()
    RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
    RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "").strip()
    RAZORPAYX_ACCOUNT_NUMBER = os.getenv("RAZORPAYX_ACCOUNT_NUMBER", "").strip()

    # Personal UPI profile defaults
    DEFAULT_UPI_VPA = os.getenv("DEFAULT_UPI_VPA", "").strip()
    DEFAULT_DISPLAY_NAME = os.getenv(
        "DEFAULT_DISPLAY_NAME", "ChatShot"
    ).strip()

    # WebAuthn Biometric Settings
    WEBAUTHN_RP_ID = os.getenv("WEBAUTHN_RP_ID", "localhost").strip()
    WEBAUTHN_RP_NAME = os.getenv(
        "WEBAUTHN_RP_NAME", "ChatShot"
    ).strip()
    WEBAUTHN_ORIGIN = os.getenv("WEBAUTHN_ORIGIN", "http://127.0.0.1:5000").strip()

    # Transaction Limits & Security
    MAX_TX_AMOUNT_INR = MAX_TRANSACTION_AMOUNT_INR
    MAX_TX_AMOUNT_PAISE = MAX_TRANSACTION_AMOUNT_PAISE
    MAX_DAILY_AMOUNT_PAISE = MAX_DAILY_AMOUNT_PAISE
    ALLOW_LIVE_PAYMENTS = os.getenv("ALLOW_LIVE_PAYMENTS", "false").lower() == "true"
    RATELIMIT_ENABLED = os.getenv("RATELIMIT_ENABLED", "true").lower() == "true"
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://").strip()
    LIMIT_EXCEEDED_MESSAGE = LIMIT_EXCEEDED_MESSAGE
    INTENT_TTL_SECONDS = 300
    MAX_PIN_ATTEMPTS = 5
    LOCKOUT_MINUTES = 15
