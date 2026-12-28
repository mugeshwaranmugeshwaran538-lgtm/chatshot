"""QR code generation/scanning and authorized Razorpay Sandbox / Webhook tests."""

from __future__ import annotations

import hashlib
import hmac
import json

from tests.conftest import auth_headers, register_and_login


def test_my_qr_generation_and_scan_never_auto_executes(client):
    _, csrf_token, _ = register_and_login(client, upi_vpa="arjun@okaxis")

    # Generate personal UPI QR
    my_qr = client.get("/api/qr/my?amount=350&note=Coffee")
    assert my_qr.status_code == 200
    qr_data = my_qr.get_json()
    assert qr_data["configured"] is True
    assert qr_data["upi_vpa"] == "arjun@okaxis"
    assert qr_data["qr_data_url"].startswith("data:image/png;base64,")
    assert "am=350.00" in qr_data["upi_uri"]

    # Over-limit personal QR request blocked
    over_qr = client.get("/api/qr/my?amount=25000")
    assert over_qr.status_code == 400
    assert over_qr.get_json()["error"] == "Maximum transaction limit is ₹20,000."

    # Scan/parse valid UPI QR -> never auto-executes payment
    scan = client.post(
        "/api/qr/parse",
        headers=auth_headers(csrf_token),
        json={"payload": "upi://pay?pa=store@okicici&pn=Fresh%20Mart&am=420&cu=INR&tn=Groceries"},
    )
    assert scan.status_code == 200
    parsed = scan.get_json()
    assert parsed["valid"] is True
    assert parsed["auto_executed"] is False
    assert parsed["recipient_vpa"] == "store@okicici"
    assert parsed["recipient_name"] == "Fresh Mart"
    assert parsed["amount_inr"] == "420.00"
    assert parsed["limit_exceeded"] is False

    # Ensure zero transactions were created just by scanning
    hist = client.get("/api/payments/history").get_json()["transactions"]
    assert len(hist) == 0

    # Scan over-limit UPI QR -> flags warning
    scan_over = client.post(
        "/api/qr/parse",
        headers=auth_headers(csrf_token),
        json={"payload": "upi://pay?pa=store@okicici&pn=Big%20Store&am=20001&cu=INR"},
    ).get_json()
    assert scan_over["limit_exceeded"] is True
    assert scan_over["warning"] == "Maximum transaction limit is ₹20,000."


def test_receive_razorpay_sandbox_and_webhook_verification(app, client, monkeypatch):
    app.config["RAZORPAY_KEY_ID"] = "rzp_test_demo123"
    app.config["RAZORPAY_KEY_SECRET"] = "rzp_secret_demo"
    app.config["RAZORPAY_WEBHOOK_SECRET"] = "whsec_test_12345"

    _, csrf_token, _ = register_and_login(client, upi_vpa="arjun@okaxis")

    # Mock Razorpay order creation
    monkeypatch.setattr(
        "app.payment_provider.PaymentGateway.create_receive_order",
        lambda self, **kwargs: {
            "provider": "RAZORPAY_SANDBOX",
            "status": "PENDING_PROVIDER",
            "order_id": "order_test_999",
            "key_id": "rzp_test_demo123",
            "amount_paise": kwargs["amount_paise"],
            "currency": "INR",
            "upi_uri": "upi://pay?pa=arjun@okaxis&pn=Arjun%20S&am=750.00&cu=INR",
            "message": "Razorpay Sandbox order created.",
        },
    )

    create_res = client.post(
        "/api/payments/receive/create",
        headers=auth_headers(csrf_token),
        json={"amount": "750", "note": "Design Fee"},
    )
    assert create_res.status_code == 200
    created = create_res.get_json()
    assert created["razorpay_checkout"]["enabled"] is True
    assert created["razorpay_checkout"]["order_id"] == "order_test_999"

    # Webhook with invalid signature must return 401
    bad_wh = client.post(
        "/api/payments/webhook/razorpay",
        data=json.dumps({"event": "payment.captured"}),
        headers={"X-Razorpay-Signature": "invalid", "Content-Type": "application/json"},
    )
    assert bad_wh.status_code == 401

    # Valid HMAC-SHA256 webhook updates transaction to SUCCESS & creates notification
    payload = json.dumps(
        {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_test_777",
                        "order_id": "order_test_999",
                        "amount": 75000,
                        "method": "upi",
                        "vpa": "karthik@okhdfcbank",
                    }
                }
            },
        }
    )
    sig = hmac.new(
        b"whsec_test_12345", payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    good_wh = client.post(
        "/api/payments/webhook/razorpay",
        data=payload,
        headers={"X-Razorpay-Signature": sig, "Content-Type": "application/json"},
    )
    assert good_wh.status_code == 200

    summary = client.get("/api/payments/summary").get_json()
    assert summary["total_received_inr"] == "750.00"
    assert summary["received_count"] == 1

    hist = client.get("/api/payments/history?direction=RECEIVED").get_json()["transactions"]
    assert hist[0]["status"] == "SUCCESS"
    assert hist[0]["counterparty_vpa"] == "karthik@okhdfcbank"
    assert hist[0]["provider_payment_id"] == "pay_test_777"

    # A stale payment.failed webhook must not downgrade a SUCCESS transaction
    stale_payload = json.dumps(
        {
            "event": "payment.failed",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_test_777",
                        "order_id": "order_test_999",
                        "amount": 75000,
                        "error_description": "late failure",
                    }
                }
            },
        }
    )
    stale_sig = hmac.new(
        b"whsec_test_12345", stale_payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    stale_wh = client.post(
        "/api/payments/webhook/razorpay",
        data=stale_payload,
        headers={"X-Razorpay-Signature": stale_sig, "Content-Type": "application/json"},
    )
    assert stale_wh.status_code == 200
    assert stale_wh.get_json().get("ignored") == "terminal_status"

    # Verify status stayed SUCCESS
    hist_after = client.get("/api/payments/history?direction=RECEIVED").get_json()["transactions"]
    assert hist_after[0]["status"] == "SUCCESS"


def test_webhook_rejects_amount_mismatch(app, client, monkeypatch):
    app.config["RAZORPAY_KEY_ID"] = "rzp_test_demo123"
    app.config["RAZORPAY_KEY_SECRET"] = "rzp_secret_demo"
    app.config["RAZORPAY_WEBHOOK_SECRET"] = "whsec_test_12345"

    _, csrf_token, _ = register_and_login(client, username="whamt", upi_vpa="whamt@okaxis")
    monkeypatch.setattr(
        "app.payment_provider.PaymentGateway.create_receive_order",
        lambda self, **kwargs: {
            "provider": "RAZORPAY_SANDBOX",
            "status": "PENDING_PROVIDER",
            "order_id": "order_amt_1",
            "key_id": "rzp_test_demo123",
            "amount_paise": kwargs["amount_paise"],
            "currency": "INR",
            "upi_uri": "upi://pay?pa=whamt@okaxis&pn=Arjun%20S&am=500.00&cu=INR",
            "message": "Razorpay Sandbox order created.",
        },
    )
    create_res = client.post(
        "/api/payments/receive/create",
        headers=auth_headers(csrf_token),
        json={"amount": "500", "note": "Invoice"},
    )
    assert create_res.status_code == 200

    bad_amount_payload = json.dumps(
        {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_amt_bad",
                        "order_id": "order_amt_1",
                        "amount": 100,  # ₹1 instead of ₹500
                        "method": "upi",
                    }
                }
            },
        }
    )
    sig = hmac.new(
        b"whsec_test_12345", bad_amount_payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    res = client.post(
        "/api/payments/webhook/razorpay",
        data=bad_amount_payload,
        headers={"X-Razorpay-Signature": sig, "Content-Type": "application/json"},
    )
    assert res.status_code == 400
    assert "mismatch" in res.get_json()["error"].lower()


def test_app_link_qr_endpoint(client):
    register_and_login(client, username="phoneuser", upi_vpa="phone@okaxis")
    res = client.get("/api/qr/app-link")
    assert res.status_code == 200
    data = res.get_json()
    assert data["url"].startswith("http")
    assert data["qr_data_url"].startswith("data:image/png;base64,")
