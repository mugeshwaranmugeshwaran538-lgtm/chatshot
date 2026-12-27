"""Multilingual (English, Tamil, Hindi, Telugu, Malayalam, Kannada) AI Payment & Voice Assistant.

Powered by OpenAI API when configured, with a deterministic multilingual fallback.

Security invariants:
- NEVER executes payments directly from voice or chat commands.
- ALWAYS enforces the ₹20,000 transaction limit.
- Grounds all financial answers in the user's real SQLite transaction records.
"""

from __future__ import annotations

import json
import logging
import re
from decimal import Decimal
from typing import Any

from flask import current_app
from openai import OpenAI

from app.config import (
    LIMIT_EXCEEDED_MESSAGE,
    MAX_TRANSACTION_AMOUNT_INR,
    SUPPORTED_LANGUAGES,
    Config,
)
from app.security import format_inr_from_paise

logger = logging.getLogger(__name__)

SCRIPT_PATTERNS = (
    ("ta", re.compile(r"[\u0B80-\u0BFF]")),  # Tamil
    ("hi", re.compile(r"[\u0900-\u097F]")),  # Devanagari (Hindi)
    ("te", re.compile(r"[\u0C00-\u0C7F]")),  # Telugu
    ("kn", re.compile(r"[\u0C80-\u0CFF]")),  # Kannada
    ("ml", re.compile(r"[\u0D00-\u0D7F]")),  # Malayalam
)

AMOUNT_RE = re.compile(
    r"(?:₹|rs\.?|inr|rupees?|ரூபாய்|ரூ|रुपये|रुपए|రూపాయలు|രൂപ|ರೂಪಾಯಿ)?\s*(\d+(?:[.,]\d{1,2})?)",
    re.IGNORECASE,
)
VPA_RE = re.compile(r"\b([a-zA-Z0-9._-]{2,64}@[a-zA-Z0-9.-]{2,64})\b")

SYSTEM_PROMPT = """You are ChatShot, a helpful, security-first multilingual UPI payment assistant supporting English (en), Tamil (ta), Hindi (hi), Telugu (te), Malayalam (ml), Kannada (kn), and other user languages.

CRITICAL SECURITY RULES:
1. NEVER claim a payment has been sent or executed from chat or voice alone. Voice/chat can only open the Send Money preview for explicit user review and confirmation.
2. Maximum single transaction limit is ₹20,000. If a user asks to send more than ₹20,000, refuse and include the exact sentence: "Maximum transaction limit is ₹20,000."
3. Never ask for or accept a bank UPI PIN.
4. Reply in the same language as the user (Tamil, Hindi, Telugu, Malayalam, Kannada, English, or the user's requested language).
5. Answer transaction, received-amount, and navigation questions using ONLY the provided user_context JSON. Do not invent balances or transactions. Notice that tracked UPI net flow is computed from this app's verified transactions, not a live bank account balance.

Respond strictly as a JSON object with these keys:
{
  "reply": "Clear helpful response in the user's language",
  "language": "en" | "ta" | "hi" | "te" | "ml" | "kn",
  "action": "NONE" | "NAVIGATE" | "PREPARE_SEND" | "SHOW_SUMMARY",
  "target": null | "dashboard" | "send" | "receive" | "scan-qr" | "my-qr" | "voice" | "history" | "chat",
  "amount_inr": null or string like "500.00",
  "recipient_vpa": null or string,
  "recipient_name": null or string,
  "note": null or string
}
"""


def detect_language(text: str, hint: str | None = None) -> str:
    """Detect language from Unicode script or Romanized markers, defaulting to hint/en."""
    for lang_code, pattern in SCRIPT_PATTERNS:
        if pattern.search(text or ""):
            return lang_code

    lowered = (text or "").lower()
    tamil_roman = (
        "anuppu", "evvalavu", "panam", "panni", "pannu",
        "enaku", "enakku", "enathu", "vandhiruku", "vanthiruku", "kaatu", "varalaru",
    )
    hindi_roman = (
        "bhejo", "bhejna", "kitna", "paisa", "paise", "rupaiye", "rupaye",
        "dikhao", "mera", "meri", "khata", "aaya", "karo",
    )
    telugu_roman = ("pampu", "entha", "dabbu", "chupinchu", "naa")
    malayalam_roman = ("ayakkuka", "ethra", "panam", "kanikku")
    kannada_roman = ("kalisi", "eshtu", "hana", "torisi")

    if any(m in lowered for m in tamil_roman):
        return "ta"
    if any(m in lowered for m in hindi_roman):
        return "hi"
    if any(m in lowered for m in telugu_roman):
        return "te"
    if any(m in lowered for m in malayalam_roman):
        return "ml"
    if any(m in lowered for m in kannada_roman):
        return "kn"

    if hint and hint in SUPPORTED_LANGUAGES:
        # Respect explicit non-English hint when input is short/ambiguous (e.g. "QR scan", "balance")
        if hint != "en" and not any(w in lowered for w in ("show my", "send ", "how much", "history")):
            return hint
        if not text:
            return hint
    return "en"


def build_user_financial_context(db: Any, user_row: Any) -> dict[str, Any]:
    """Compute real SQLite summary and recent transactions for grounded AI answers."""
    user_id = user_row["id"]
    rows = db.execute(
        """
        SELECT tx_id, direction, counterparty_name, counterparty_vpa,
               amount_paise, status, provider, created_at, note
        FROM transactions
        WHERE user_id = ?
        ORDER BY created_at DESC
        LIMIT 20
        """,
        (user_id,),
    ).fetchall()

    pending_count = 0
    recent = []
    for row in rows:
        if row["status"] in {"PENDING_PROVIDER", "PROCESSING", "CREATED"}:
            pending_count += 1
        recent.append(
            {
                "tx_id": row["tx_id"],
                "direction": row["direction"],
                "counterparty_name": row["counterparty_name"] or "",
                "counterparty_vpa": row["counterparty_vpa"] or "",
                "amount_inr": format_inr_from_paise(int(row["amount_paise"])),
                "status": row["status"],
                "provider": row["provider"],
                "created_at": row["created_at"],
                "note": row["note"] or "",
            }
        )

    totals = db.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN direction='SENT' AND status='SUCCESS' THEN amount_paise ELSE 0 END), 0) AS sent_paise,
            COALESCE(SUM(CASE WHEN direction='RECEIVED' AND status='SUCCESS' THEN amount_paise ELSE 0 END), 0) AS recv_paise,
            COUNT(*) AS total_count
        FROM transactions
        WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()

    total_sent_paise = int(totals["sent_paise"])
    total_recv_paise = int(totals["recv_paise"])
    net_flow_paise = total_recv_paise - total_sent_paise

    return {
        "user": {
            "full_name": user_row["full_name"],
            "upi_vpa": user_row["upi_vpa"] or "",
        },
        "summary": {
            "total_received_inr": format_inr_from_paise(total_recv_paise),
            "total_sent_inr": format_inr_from_paise(total_sent_paise),
            "tracked_net_balance_inr": format_inr_from_paise(net_flow_paise),
            "total_transactions": int(totals["total_count"]),
            "pending_transactions": pending_count,
            "max_transaction_limit_inr": f"{MAX_TRANSACTION_AMOUNT_INR:.2f}",
        },
        "recent_transactions": recent[:8],
    }


def _extract_amount(text: str) -> Decimal | None:
    for match in AMOUNT_RE.finditer(text or ""):
        raw = match.group(1).replace(",", "")
        try:
            val = Decimal(raw)
            if val > 0:
                return val.quantize(Decimal("0.01"))
        except Exception:
            continue
    return None


LOCALIZED_REPLIES: dict[str, dict[str, str]] = {
    "en": {
        "scan_qr": "Opening the QR Code Scanner. After scanning, review the recipient details and confirm before paying.",
        "my_qr": "Opening your personal UPI QR code.",
        "history": "Showing your transaction history. Total transactions: {total} (Received: ₹{recv}, Sent: ₹{sent}).",
        "received": "Your verified total received amount is ₹{recv}. Pending transactions: {pending}.",
        "balance": "Your tracked net balance in this app is ₹{net} (Received: ₹{recv}, Sent: ₹{sent}). For bank security, your live bank balance stays inside your authorized bank/UPI app.",
        "limit": LIMIT_EXCEEDED_MESSAGE,
        "prepare_send_amt": "Prepared Send Money for ₹{amt}. For your security, voice commands never execute payments automatically — please review the recipient details and confirm explicitly.",
        "prepare_send_no_amt": "Opening Send Money. Enter the recipient UPI ID and amount (max ₹20,000) to review and confirm.",
        "receive": "Opening Receive Money so you can create a UPI request or Razorpay Sandbox Checkout.",
        "help": "Hello! I am ChatShot, your AI payment assistant. You can ask me in English, Tamil, Hindi, Telugu, Malayalam, or Kannada to prepare a payment (up to ₹20,000), check received money, open the QR scanner, or view your history.",
    },
    "ta": {
        "scan_qr": "QR ஸ்கேனர் திறக்கப்படுகிறது. ஸ்கேன் செய்த பிறகு பெறுநர் விவரங்களைச் சரிபார்த்து உறுதிப்படுத்தவும்.",
        "my_qr": "உங்கள் தனிப்பட்ட UPI QR குறியீடு திறக்கப்படுகிறது.",
        "history": "உங்கள் பரிவர்த்தனை வரலாறு திறக்கப்படுகிறது. மொத்த பரிவர்த்தனைகள்: {total}. பெற்றது: ₹{recv}, அனுப்பியது: ₹{sent}.",
        "received": "இதுவரை உறுதிப்படுத்தப்பட்ட பெறப்பட்ட தொகை: ₹{recv}. நிலுவையில் உள்ள பரிவர்த்தனைகள்: {pending}.",
        "balance": "இந்த செயலியில் கண்காணிக்கப்பட்ட நிகர இருப்பு: ₹{net} (பெற்றது: ₹{recv}, அனுப்பியது: ₹{sent}). பாதுகாப்பு காரணங்களுக்காக நேரடி வங்கி இருப்பு உங்கள் UPI/வங்கி செயலியில் மட்டுமே காட்டப்படும்.",
        "limit": f"அதிகபட்ச பரிவர்த்தனை வரம்பு ₹20,000 மட்டுமே. {LIMIT_EXCEEDED_MESSAGE}",
        "prepare_send_amt": "₹{amt} அனுப்புவதற்கான Send Money திரை தயார் செய்யப்பட்டது. பாதுகாப்பிற்காக குரல் கட்டளை மூலம் தானாக பணம் அனுப்பப்படாது — பெறுநர் விவரங்களைச் சரிபார்த்து உறுதிப்படுத்தவும்.",
        "prepare_send_no_amt": "பணம் அனுப்பும் திரை திறக்கப்படுகிறது. தொகை மற்றும் பெறுநர் UPI ID-ஐ உள்ளிட்டு உறுதிப்படுத்தவும்.",
        "receive": "பணம் பெறும் திரை திறக்கப்படுகிறது.",
        "help": "வணக்கம்! நான் உங்கள் தனிப்பட்ட AI கட்டண உதவியாளர். '500 ரூபாய் அனுப்பு', 'எவ்வளவு பணம் வந்திருக்கு?', 'QR code scan பண்ணு', அல்லது 'எனது balance எவ்வளவு?' என்று கேட்கலாம். அதிகபட்ச வரம்பு ₹20,000.",
    },
    "hi": {
        "scan_qr": "QR कोड स्कैनर खोला जा रहा है। स्कैन करने के बाद प्राप्तकर्ता का विवरण जांचकर पुष्टि करें।",
        "my_qr": "आपका व्यक्तिगत UPI QR कोड खोला जा रहा है।",
        "history": "आपका लेन-देन इतिहास दिखाया जा रहा है। कुल लेन-देन: {total} (प्राप्त: ₹{recv}, भेजा गया: ₹{sent})।",
        "received": "अब तक कुल प्राप्त सत्यापित राशि ₹{recv} है। लंबित लेन-देन: {pending}।",
        "balance": "इस ऐप में ट्रैक किया गया नेट बैलेंस ₹{net} है (प्राप्त: ₹{recv}, भेजा गया: ₹{sent})। बैंक सुरक्षा के लिए लाइव बैंक बैलेंस केवल आपके अधिकृत UPI/बैंक ऐप में रहता है।",
        "limit": f"अधिकतम लेन-देन सीमा ₹20,000 है। {LIMIT_EXCEEDED_MESSAGE}",
        "prepare_send_amt": "₹{amt} भेजने के लिए Send Money स्क्रीन तैयार है। सुरक्षा के लिए वॉइस कमांड से भुगतान अपने आप नहीं होता — कृपया विवरण जांचकर पुष्टि करें।",
        "prepare_send_no_amt": "Send Money खोला जा रहा है। राशि (अधिकतम ₹20,000) और प्राप्तकर्ता UPI ID दर्ज करके पुष्टि करें।",
        "receive": "पैसे प्राप्त करने के लिए Receive Money स्क्रीन खोली जा रही है।",
        "help": "नमस्ते! मैं आपका पर्सनल AI पेमेंट एजेंट हूँ। आप हिन्दी, तमिल, अंग्रेज़ी, तेलुगु, मलयालम या कन्नड़ में भुगतान तैयार करने, प्राप्त राशि देखने या QR स्कैन करने के लिए पूछ सकते हैं।",
    },
    "te": {
        "scan_qr": "QR కోడ్ స్కానర్ తెరవబడుతోంది. స్కాన్ చేసిన తర్వాత స్వీకర్త వివరాలను పరిశీలించి నిర్ధారించండి.",
        "my_qr": "మీ వ్యక్తిగత UPI QR కోడ్ తెరవబడుతోంది.",
        "history": "మీ లావాదేవీల చరిత్ర చూపబడుతోంది. మొత్తం లావాదేవీలు: {total} (వచ్చింది: ₹{recv}, పంపింది: ₹{sent}).",
        "received": "ఇప్పటివరకు ధృవీకరించబడిన అందుకున్న మొత్తం: ₹{recv}. పెండింగ్ లావాదేవీలు: {pending}.",
        "balance": "ఈ యాప్‌లో ట్రాక్ చేయబడిన నెట్ బ్యాలెన్స్: ₹{net} (వచ్చింది: ₹{recv}, పంపింది: ₹{sent}). బ్యాంక్ భద్రత కోసం లైవ్ బ్యాంక్ బ్యాలెన్స్ మీ UPI/బ్యాంక్ యాప్‌లో మాత్రమే ఉంటుంది.",
        "limit": f"గరిష్ట లావాదేవీ పరిమితి ₹20,000 మాత్రమే. {LIMIT_EXCEEDED_MESSAGE}",
        "prepare_send_amt": "₹{amt} పంపడానికి Send Money సిద్ధంగా ఉంది. భద్రత కోసం వాయిస్ కమాండ్ ద్వారా ఆటోమేటిక్‌గా చెల్లింపు జరగదు — వివరాలను పరిశీలించి నిర్ధారించండి.",
        "prepare_send_no_amt": "Send Money తెరవబడుతోంది. మొత్తం (గరిష్టం ₹20,000) మరియు UPI ID నమోదు చేసి నిర్ధారించండి.",
        "receive": "డబ్బు స్వీకరించడానికి Receive Money తెరవబడుతోంది.",
        "help": "నమస్కారం! నేను మీ పర్సనల్ AI పేమెంట్ ఏజెంట్‌ని. మీరు తెలుగు, తమిళం, హిందీ, మలయాళం, కన్నడ లేదా ఇంగ్లీష్‌లో అడగవచ్చు.",
    },
    "ml": {
        "scan_qr": "QR കോഡ് സ്കാനർ തുറക്കുന്നു. സ്കാൻ ചെയ്ത ശേഷം സ്വീകർത്താവിന്റെ വിവരങ്ങൾ പരിശോധിച്ച് സ്ഥിരീകരിക്കുക.",
        "my_qr": "നിങ്ങളുടെ സ്വകാര്യ UPI QR കോഡ് തുറക്കുന്നു.",
        "history": "നിങ്ങളുടെ ഇടപാട് ചരിത്രം കാണിക്കുന്നു. ആകെ ഇടപാടുകൾ: {total} (ലഭിച്ചത്: ₹{recv}, അയച്ചത്: ₹{sent}).",
        "received": "ഇതുവരെ സ്ഥിരീകരിച്ച ലഭിച്ച തുക: ₹{recv}. തീർപ്പാകാത്ത ഇടപാടുകൾ: {pending}.",
        "balance": "ഈ ആപ്പിൽ രേഖപ്പെടുത്തിയ നെറ്റ് ബാലൻസ്: ₹{net} (ലഭിച്ചത്: ₹{recv}, അയച്ചത്: ₹{sent}). ബാങ്ക് സുരക്ഷയ്ക്കായി തത്സമയ ബാലൻസ് നിങ്ങളുടെ UPI/ബാങ്ക് ആപ്പിൽ മാത്രമായിരിക്കും.",
        "limit": f"പരമാവധി ഇടപാട് പരിധി ₹20,000 ആണ്. {LIMIT_EXCEEDED_MESSAGE}",
        "prepare_send_amt": "₹{amt} അയയ്ക്കുന്നതിനായി Send Money തയ്യാറാക്കി. സുരക്ഷയ്ക്കായി വോയ്സ് കമാൻഡിലൂടെ പണം സ്വയമേവ അയയ്ക്കില്ല — വിവരങ്ങൾ പരിശോധിച്ച് സ്ഥിരീകരിക്കുക.",
        "prepare_send_no_amt": "Send Money തുറക്കുന്നു. തുകയും (പരമാവധി ₹20,000) UPI ID-യും നൽകി സ്ഥിരീകരിക്കുക.",
        "receive": "പണം സ്വീകരിക്കുന്നതിനായി Receive Money തുറക്കുന്നു.",
        "help": "നമസ്കാരം! ഞാൻ നിങ്ങളുടെ പേഴ്സണൽ AI പേയ്മെന്റ് ഏജന്റാണ്. മലയാളം, തമിഴ്, ഹിന്ദി, തെലുങ്ക്, കന്നഡ, ഇംഗ്ലീഷ് എന്നിവയിൽ സംസാരിക്കാം.",
    },
    "kn": {
        "scan_qr": "QR ಕೋಡ್ ಸ್ಕ್ಯಾನರ್ ತೆರೆಯಲಾಗುತ್ತಿದೆ. ಸ್ಕ್ಯಾನ್ ಮಾಡಿದ ನಂತರ ಸ್ವೀಕರಿಸುವವರ ವಿವರಗಳನ್ನು ಪರಿಶೀಲಿಸಿ ದೃಢೀಕರಿಸಿ.",
        "my_qr": "ನಿಮ್ಮ ವೈಯಕ್ತಿಕ UPI QR ಕೋಡ್ ತೆರೆಯಲಾಗುತ್ತಿದೆ.",
        "history": "ನಿಮ್ಮ ವಹಿವಾಟು ಇತಿಹಾಸವನ್ನು ತೋರಿಸಲಾಗುತ್ತಿದೆ. ಒಟ್ಟು ವಹಿವಾಟುಗಳು: {total} (ಸ್ವೀಕರಿಸಿದ: ₹{recv}, ಕಳುಹಿಸಿದ: ₹{sent}).",
        "received": "ಇದುವರೆಗೆ ದೃಢೀಕರಿಸಿದ ಸ್ವೀಕರಿಸಿದ ಮೊತ್ತ: ₹{recv}. ಬಾಕಿ ಇರುವ ವಹಿವಾಟುಗಳು: {pending}.",
        "balance": "ಈ ಆ್ಯಪ್‌ನಲ್ಲಿ ಟ್ರ್ಯಾಕ್ ಮಾಡಲಾದ ನಿವ್ವಳ ಬ್ಯಾಲೆನ್ಸ್: ₹{net} (ಸ್ವೀಕರಿಸಿದ: ₹{recv}, ಕಳುಹಿಸಿದ: ₹{sent}). ಬ್ಯಾಂಕ್ ಭದ್ರತೆಗಾಗಿ ಲೈವ್ ಬ್ಯಾಲೆನ್ಸ್ ನಿಮ್ಮ UPI/ಬ್ಯಾಂಕ್ ಆ್ಯಪ್‌ನಲ್ಲಿ ಮಾತ್ರ ಇರುತ್ತದೆ.",
        "limit": f"ಗರಿಷ್ಠ ವಹಿವಾಟು ಮಿತಿ ₹20,000 ಮಾತ್ರ. {LIMIT_EXCEEDED_MESSAGE}",
        "prepare_send_amt": "₹{amt} ಕಳುಹಿಸಲು Send Money ಸಿದ್ಧವಾಗಿದೆ. ಭದ್ರತೆಗಾಗಿ ಧ್ವನಿ ಆಜ್ಞೆಯಿಂದ ಪಾವತಿ ಸ್ವಯಂಚಾಲಿತವಾಗಿ ನಡೆಯುವುದಿಲ್ಲ — ದಯವಿಟ್ಟು ವಿವರಗಳನ್ನು ಪರಿಶೀಲಿಸಿ ದೃಢೀಕರಿಸಿ.",
        "prepare_send_no_amt": "Send Money ತೆರೆಯಲಾಗುತ್ತಿದೆ. ಮೊತ್ತ (ಗರಿಷ್ಠ ₹20,000) ಮತ್ತು UPI ID ನಮೂದಿಸಿ ದೃಢೀಕರಿಸಿ.",
        "receive": "ಹಣ ಸ್ವೀಕರಿಸಲು Receive Money ತೆರೆಯಲಾಗುತ್ತಿದೆ.",
        "help": "ನಮಸ್ಕಾರ! ನಾನು ನಿಮ್ಮ ಪರ್ಸನಲ್ AI ಪೇಮೆಂಟ್ ಏಜೆಂಟ್. ನೀವು ಕನ್ನಡ, ತಮಿಳು, ಹಿಂದಿ, ತೆಲುಗು, ಮಲಯಾಳಂ ಅಥವಾ ಇಂಗ್ಲಿಷ್‌ನಲ್ಲಿ ಕೇಳಬಹುದು.",
    },
}


def _has_keyword(lowered_text: str, keywords: tuple[str, ...]) -> bool:
    """Match ASCII keywords on word boundaries to avoid false positives like 'display' -> 'pay'."""
    for kw in keywords:
        if kw.isascii() and kw.replace(" ", "").isalpha():
            if re.search(rf"\b{re.escape(kw)}\b", lowered_text):
                return True
        elif kw in lowered_text:
            return True
    return False


def _rule_based_assistant(
    message: str,
    context: dict[str, Any],
    language_hint: str | None = None,
) -> dict[str, Any]:
    """Deterministic multilingual intent & Q&A fallback."""
    lang = detect_language(message, language_hint)
    tpl = LOCALIZED_REPLIES.get(lang, LOCALIZED_REPLIES["en"])
    lowered = (message or "").lower()
    summary = context["summary"]

    # 1. QR Scanner command
    if "qr" in lowered and any(
        k in lowered
        for k in (
            "scan", "ஸ்கேன்", "பண்ணு", "camera", "open", "திற",
            "स्कैन", "स्केन", "करो", "खोलो",
            "స్కాన్", "చెయ్యి", "తెరువు",
            "സ്കാൻ", "തുറക്കൂ",
            "ಸ್ಕ್ಯಾನ್", "ತೆರೆ",
        )
    ):
        return {
            "reply": tpl["scan_qr"],
            "language": lang,
            "action": "NAVIGATE",
            "target": "scan-qr",
            "amount_inr": None,
            "recipient_vpa": None,
            "recipient_name": None,
            "note": None,
            "mode": "local_multilingual",
        }

    # 2. My QR Code command
    if any(
        k in lowered
        for k in ("my qr", "என் qr", "எனது qr", "मेरा qr", "నా qr", "എന്റെ qr", "ನನ್ನ qr")
    ):
        return {
            "reply": tpl["my_qr"],
            "language": lang,
            "action": "NAVIGATE",
            "target": "my-qr",
            "amount_inr": None,
            "recipient_vpa": None,
            "recipient_name": None,
            "note": None,
            "mode": "local_multilingual",
        }

    # 3. Transaction history command
    if any(
        k in lowered
        for k in (
            "history", "transactions", "வரலாறு", "பரிவர்த்தனை", "பட்டியல்",
            "इतिहास", "लेन-देन", "लेनदेन", "dikhao",
            "చరిత్ర", "లావాదేవీ",
            "ചരിത്രം", "ഇടപാട്",
            "ಇತಿಹಾಸ", "ವಹಿವಾಟು",
        )
    ):
        reply = tpl["history"].format(
            total=summary["total_transactions"],
            recv=summary["total_received_inr"],
            sent=summary["total_sent_inr"],
        )
        return {
            "reply": reply,
            "language": lang,
            "action": "NAVIGATE",
            "target": "history",
            "amount_inr": None,
            "recipient_vpa": None,
            "recipient_name": None,
            "note": None,
            "mode": "local_multilingual",
        }

    # 4. Received amount query
    if any(
        k in lowered
        for k in (
            "received", "வந்திருக்கு", "வந்தது", "எவ்வளவு பணம்", "incoming", "பெற்ற",
            "मिला", "आया", "प्राप्त", "कितने पैसे", "aaya",
            "వచ్చింది", "అందుకున్న", "ఎంత డబ్బు",
            "ലഭിച്ചു", "വന്നു", "എത്ര പണം",
            "ಬಂದಿದೆ", "ಸ್ವೀಕರಿಸಿದ", "ಎಷ್ಟು ಹಣ",
        )
    ):
        reply = tpl["received"].format(
            recv=summary["total_received_inr"],
            pending=summary["pending_transactions"],
        )
        return {
            "reply": reply,
            "language": lang,
            "action": "SHOW_SUMMARY",
            "target": "receive",
            "amount_inr": None,
            "recipient_vpa": None,
            "recipient_name": None,
            "note": None,
            "mode": "local_multilingual",
        }

    # 5. Balance / net tracked summary query
    if any(
        k in lowered
        for k in (
            "balance", "இருப்பு", "பேலன்ஸ்",
            "बैलेंस", "खाता", "khata",
            "బ్యాలెన్స్", "ബാലൻസ്", "ಬ್ಯಾಲೆನ್ಸ್",
        )
    ):
        reply = tpl["balance"].format(
            net=summary["tracked_net_balance_inr"],
            recv=summary["total_received_inr"],
            sent=summary["total_sent_inr"],
        )
        return {
            "reply": reply,
            "language": lang,
            "action": "SHOW_SUMMARY",
            "target": "dashboard",
            "amount_inr": None,
            "recipient_vpa": None,
            "recipient_name": None,
            "note": None,
            "mode": "local_multilingual",
        }

    # 6. Send money command
    if _has_keyword(
        lowered,
        (
            "send", "pay", "transfer", "அனுப்பு", "செலுத்து", "பணம்",
            "भेजो", "भेजें", "भेजना", "bhejo", "रुपये", "रुपए",
            "పంపు", "పంపండి", "రూపాయలు",
            "അയക്കൂ", "അയയ്ക്കുക", "രൂപ",
            "ಕಳುಹಿಸಿ", "ಕಳಿಸು", "ರೂಪಾಯಿ",
        ),
    ):
        amount = _extract_amount(message)
        vpa_match = VPA_RE.search(message or "")
        vpa = vpa_match.group(1) if vpa_match else None

        if amount is not None and amount > MAX_TRANSACTION_AMOUNT_INR:
            return {
                "reply": tpl["limit"],
                "language": lang,
                "action": "NONE",
                "target": "send",
                "amount_inr": None,
                "recipient_vpa": vpa,
                "recipient_name": None,
                "note": None,
                "mode": "local_multilingual",
            }

        amt_str = f"{amount:.2f}" if amount is not None else None
        reply = (
            tpl["prepare_send_amt"].format(amt=amt_str)
            if amt_str
            else tpl["prepare_send_no_amt"]
        )
        return {
            "reply": reply,
            "language": lang,
            "action": "PREPARE_SEND",
            "target": "send",
            "amount_inr": amt_str,
            "recipient_vpa": vpa,
            "recipient_name": None,
            "note": None,
            "mode": "local_multilingual",
        }

    # 7. Receive money navigation
    if any(
        k in lowered
        for k in (
            "receive", "request", "பெறு", "வசூல்",
            "प्राप्त", "मांग", "స్వీకరించు", "സ്വീകരിക്കുക", "ಸ್ವೀಕರಿಸಿ",
        )
    ):
        return {
            "reply": tpl["receive"],
            "language": lang,
            "action": "NAVIGATE",
            "target": "receive",
            "amount_inr": None,
            "recipient_vpa": None,
            "recipient_name": None,
            "note": None,
            "mode": "local_multilingual",
        }

    # 8. Help / fallback
    return {
        "reply": tpl["help"],
        "language": lang,
        "action": "NONE",
        "target": None,
        "amount_inr": None,
        "recipient_vpa": None,
        "recipient_name": None,
        "note": None,
        "mode": "local_multilingual",
    }


def process_ai_message(
    message: str,
    db: Any,
    user_row: Any,
    language_hint: str | None = None,
) -> dict[str, Any]:
    """Process a user chat/voice query using OpenAI API when configured, with multilingual fallback."""
    context = build_user_financial_context(db, user_row)
    detected_lang = detect_language(message, language_hint)

    api_key = current_app.config.get("OPENAI_API_KEY", "") if current_app else Config.OPENAI_API_KEY
    model_name = current_app.config.get("OPENAI_MODEL", Config.OPENAI_MODEL) if current_app else Config.OPENAI_MODEL
    if not api_key:
        return _rule_based_assistant(message, context, detected_lang)

    try:
        client = OpenAI(api_key=api_key, timeout=20.0)
        response = client.chat.completions.create(
            model=model_name,
            temperature=0.2,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "user_message": message,
                            "detected_language_hint": detected_lang,
                            "user_context": context,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
        )
        raw_content = response.choices[0].message.content or "{}"
        parsed = json.loads(raw_content)

        raw_amt = parsed.get("amount_inr")
        safe_amt: str | None = None
        if raw_amt is not None and str(raw_amt).strip() != "":
            try:
                dec = Decimal(str(raw_amt).strip())
                if dec > MAX_TRANSACTION_AMOUNT_INR:
                    return {
                        "reply": LIMIT_EXCEEDED_MESSAGE,
                        "language": parsed.get("language", detected_lang),
                        "action": "NONE",
                        "target": "send",
                        "amount_inr": None,
                        "recipient_vpa": parsed.get("recipient_vpa"),
                        "recipient_name": parsed.get("recipient_name"),
                        "note": None,
                        "mode": "openai",
                    }
                if dec > 0:
                    safe_amt = f"{dec.quantize(Decimal('0.01')):.2f}"
            except Exception:
                safe_amt = None

        reply_lang = parsed.get("language")
        if reply_lang not in SUPPORTED_LANGUAGES:
            reply_lang = detected_lang

        return {
            "reply": str(parsed.get("reply") or "").strip()
            or _rule_based_assistant(message, context, detected_lang)["reply"],
            "language": reply_lang,
            "action": parsed.get("action")
            if parsed.get("action")
            in {"NONE", "NAVIGATE", "PREPARE_SEND", "SHOW_SUMMARY"}
            else "NONE",
            "target": parsed.get("target"),
            "amount_inr": safe_amt,
            "recipient_vpa": parsed.get("recipient_vpa"),
            "recipient_name": parsed.get("recipient_name"),
            "note": parsed.get("note"),
            "mode": "openai",
        }
    except Exception as exc:
        logger.warning("OpenAI API failed, falling back to multilingual engine: %s", exc)
        fallback = _rule_based_assistant(message, context, detected_lang)
        fallback["mode"] = "local_fallback"
        return fallback
