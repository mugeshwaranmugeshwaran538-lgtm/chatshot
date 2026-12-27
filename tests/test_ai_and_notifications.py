"""Bilingual Tamil & English AI Voice/Chat assistant and notification tests."""

from __future__ import annotations

from tests.conftest import auth_headers, register_and_login


def test_bilingual_tamil_and_english_voice_chat_commands(client):
    _, csrf_token, _ = register_and_login(client, upi_vpa="arjun@okaxis")

    # 1. English send command -> PREPARE_SEND only (never auto-executes)
    r1 = client.post(
        "/api/ai/chat",
        headers=auth_headers(csrf_token),
        json={"message": "Send 500 rupees."},
    ).get_json()
    assert r1["language"] == "en"
    assert r1["action"] == "PREPARE_SEND"
    assert r1["amount_inr"] == "500.00"

    # 2. Tamil send command -> PREPARE_SEND only in Tamil
    r2 = client.post(
        "/api/ai/chat",
        headers=auth_headers(csrf_token),
        json={"message": "எனக்கு 500 ரூபாய் அனுப்பு."},
    ).get_json()
    assert r2["language"] == "ta"
    assert r2["action"] == "PREPARE_SEND"
    assert r2["amount_inr"] == "500.00"

    # 3. Tamil received-money query
    r3 = client.post(
        "/api/ai/chat",
        headers=auth_headers(csrf_token),
        json={"message": "எவ்வளவு பணம் வந்திருக்கு?"},
    ).get_json()
    assert r3["language"] == "ta"
    assert "₹0.00" in r3["reply"]

    # 4. English history navigation
    r4 = client.post(
        "/api/ai/chat",
        headers=auth_headers(csrf_token),
        json={"message": "Show my transaction history."},
    ).get_json()
    assert r4["action"] == "NAVIGATE"
    assert r4["target"] == "history"

    # 5. Tamil QR scan command
    r5 = client.post(
        "/api/ai/chat",
        headers=auth_headers(csrf_token),
        json={"message": "QR code scan பண்ணு."},
    ).get_json()
    assert r5["language"] == "ta"
    assert r5["action"] == "NAVIGATE"
    assert r5["target"] == "scan-qr"

    # 6. Tamil balance query
    r6 = client.post(
        "/api/ai/chat",
        headers=auth_headers(csrf_token),
        json={"message": "எனது balance எவ்வளவு?"},
    ).get_json()
    assert r6["language"] == "ta"
    assert r6["action"] == "SHOW_SUMMARY"

    # 7. Over-limit voice command (> ₹20,000) must be blocked
    r7 = client.post(
        "/api/ai/chat",
        headers=auth_headers(csrf_token),
        json={"message": "Send 25000 rupees"},
    ).get_json()
    assert r7["action"] == "NONE"
    assert "Maximum transaction limit is ₹20,000." in r7["reply"]

    # Ensure voice/chat commands never created any transactions
    hist = client.get("/api/payments/history").get_json()["transactions"]
    assert len(hist) == 0

    # Ensure AI message history persisted
    ai_hist = client.get("/api/ai/history").get_json()["messages"]
    assert len(ai_hist) == 14


def test_additional_indian_languages_hindi_telugu_malayalam_kannada(client):
    _, csrf_token, _ = register_and_login(client, username="multilang", upi_vpa="multi@okaxis")

    # Profile update accepts new languages (e.g. Hindi)
    prof = client.post(
        "/api/auth/profile",
        headers=auth_headers(csrf_token),
        json={"preferred_language": "hi"},
    )
    assert prof.status_code == 200
    assert prof.get_json()["user"]["preferred_language"] == "hi"

    # Hindi send command
    hi_res = client.post(
        "/api/ai/chat",
        headers=auth_headers(csrf_token),
        json={"message": "500 रुपये भेजो।"},
    ).get_json()
    assert hi_res["language"] == "hi"
    assert hi_res["action"] == "PREPARE_SEND"
    assert hi_res["amount_inr"] == "500.00"

    # Telugu send command
    te_res = client.post(
        "/api/ai/chat",
        headers=auth_headers(csrf_token),
        json={"message": "500 రూపాయలు పంపు."},
    ).get_json()
    assert te_res["language"] == "te"
    assert te_res["action"] == "PREPARE_SEND"
    assert te_res["amount_inr"] == "500.00"

    # Malayalam send command
    ml_res = client.post(
        "/api/ai/chat",
        headers=auth_headers(csrf_token),
        json={"message": "500 രൂപ അയക്കൂ."},
    ).get_json()
    assert ml_res["language"] == "ml"
    assert ml_res["action"] == "PREPARE_SEND"
    assert ml_res["amount_inr"] == "500.00"

    # Kannada send command
    kn_res = client.post(
        "/api/ai/chat",
        headers=auth_headers(csrf_token),
        json={"message": "500 ರೂಪಾಯಿ ಕಳುಹಿಸಿ."},
    ).get_json()
    assert kn_res["language"] == "kn"
    assert kn_res["action"] == "PREPARE_SEND"
    assert kn_res["amount_inr"] == "500.00"


def test_word_boundary_prevents_false_send_trigger(client):
    _, csrf_token, _ = register_and_login(client, username="boundary", upi_vpa="bnd@okaxis")
    res = client.post(
        "/api/ai/chat",
        headers=auth_headers(csrf_token),
        json={"message": "Can you display 500 info?"},
    ).get_json()
    assert res["action"] == "NONE"
