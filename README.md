# ChatShot

A security-first, multilingual (**English, Tamil, Hindi, Telugu, Malayalam & Kannada**) AI-powered UPI payment assistant built with **Python + Flask + SQLite + OpenAI API + Web Speech API + Razorpay Sandbox / UPI Intent**.

## Key Features & Security Architecture

- **Send Money (UPI)**:
  - Strict **₹20,000** maximum per-transaction limit enforced on both client and server (`"Maximum transaction limit is ₹20,000."`).
  - Two-step confirmation (`prepare` -> review recipient name, UPI VPA, and amount -> explicit confirmation + App Lock PIN / WebAuthn Biometric / Password).
  - Duplicate prevention via unique UUID `idempotency_key` in SQLite and RazorpayX `X-Payout-Idempotency`.
  - **Zero UPI PIN storage**: Bank UPI PINs are rejected at the API boundary and must only be entered inside your authorized UPI app / PSP surface.
- **Receive Money (UPI + Razorpay Sandbox)**:
  - Creates authorized **Razorpay Sandbox Orders** (or signed `upi://pay` QR requests when Razorpay keys are not yet configured).
  - Verifies payments cryptographically via `razorpay.utility.verify_payment_signature` and `X-Razorpay-Signature` HMAC-SHA256 webhooks.
  - Displays verified sender details and confirmation status—never simulates fake real payments.
- **QR Code System**:
  - Camera & image upload UPI QR scanner (`html5-qrcode`) plus manual UPI URI validation.
  - Generates your personal UPI QR PNG using Python `qrcode`.
  - **Never executes payments automatically after scanning.**
- **AI Voice & Chat Assistant (6 Languages)**:
  - Supports **Web Speech API** (`en-IN`, `ta-IN`, `hi-IN`, `te-IN`, `ml-IN`, `kn-IN`) recognition and spoken replies.
  - Uses **OpenAI API** (`OPENAI_API_KEY`) with a deterministic multilingual fallback engine so core commands work out of the box.
  - Voice/chat commands only prepare forms or navigate—they **never** execute transactions autonomously.
- **Authentication & Biometrics**:
  - Password hashing (`Werkzeug` PBKDF2/scrypt), HttpOnly `SameSite=Lax` sessions, CSRF tokens (`X-CSRF-Token`), login/PIN lockout protection, and **WebAuthn Passkey / Windows Hello** biometric support.
- **Transaction History & Notifications**:
  - Filterable history (`SENT`, `RECEIVED`, `BLOCKED`, `SUCCESS`, `PENDING_PROVIDER`, `FAILED`) and live notification alerts.

## Project Structure

```text
my-personal-ai-payment-agent/
├── app/
│   ├── __init__.py
│   ├── config.py
│   ├── db.py
│   ├── security.py
│   ├── webauthn_helper.py
│   ├── upi_utils.py
│   ├── payment_provider.py
│   ├── ai_assistant.py
│   ├── routes/
│   │   ├── auth_routes.py
│   │   ├── payment_routes.py
│   │   ├── qr_routes.py
│   │   ├── ai_routes.py
│   │   └── notification_routes.py
│   ├── static/
│   │   ├── css/styles.css
│   │   └── js/ (api.js, webauthn.js, voice.js, qr.js, app.js)
│   └── templates/index.html
├── tests/
├── .env.example
├── requirements.txt
├── run.py
└── WINDOWS_SETUP.md
```

See [WINDOWS_SETUP.md](WINDOWS_SETUP.md) for step-by-step Windows installation and configuration instructions.
