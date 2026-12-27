# Windows Setup & Installation Guide — ChatShot

## 1. Prerequisites
- **Python 3.11 or 3.12** installed from https://www.python.org/downloads/windows/ (check **"Add python.exe to PATH"**).
- **Google Chrome** or **Microsoft Edge** (recommended for Web Speech API multilingual voice + WebAuthn Windows Hello biometrics + Camera QR scanning).

## 2. Create Virtual Environment & Install Dependencies
Open **PowerShell** in the project folder:

```powershell
cd "C:\Users\Periyasamy\.gemini\antigravity\scratch\my-personal-ai-payment-agent"
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

*(If PowerShell blocks `Activate.ps1`, run `.\venv\Scripts\python.exe` directly without activating.)*

## 3. Configure Environment Variables (`.env`)
Copy `.env.example` to `.env`:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and configure:
1. `SECRET_KEY`: Generate a strong random 64-character hex string:
   ```powershell
   .\venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
   ```
2. `OPENAI_API_KEY`: Your OpenAI API key for full GPT-powered multilingual AI responses (if left blank, the built-in local engine handles commands across English, Tamil, Hindi, Telugu, Malayalam, and Kannada).
3. **Razorpay Sandbox Credentials** (for authorized test-mode UPI orders, Checkout, webhooks, and RazorpayX UPI payouts):
   - Sign in to https://dashboard.razorpay.com/ and switch to **Test Mode**.
   - Create Test API Keys (`rzp_test_...`) and set `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET`.
   - Set `RAZORPAY_WEBHOOK_SECRET` when testing `/api/payments/webhook/razorpay`.
   - Optionally set `RAZORPAYX_ACCOUNT_NUMBER` from your RazorpayX Sandbox dashboard for `/v1/payouts` UPI Payout testing.
4. `DEFAULT_UPI_VPA`: Optional default UPI ID (or configure your UPI ID inside **Security -> Profile** after signing in).

## 4. Run Automated Tests
```powershell
.\venv\Scripts\python.exe -m pytest -v
```

## 5. Start the Application
```powershell
.\venv\Scripts\python.exe run.py
```

Open **http://localhost:5000** in Chrome or Edge.
*(Using `localhost` instead of `127.0.0.1` is recommended so WebAuthn Windows Hello biometrics and camera/microphone permissions work cleanly.)*
