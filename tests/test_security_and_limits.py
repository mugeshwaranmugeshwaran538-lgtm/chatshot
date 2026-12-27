"""Security, CSRF, UPI-PIN rejection, ₹20,000 limit, and idempotency tests."""

from __future__ import annotations

from tests.conftest import auth_headers, new_idempotency_key, register_and_login


def test_auth_hides_hashes_and_enforces_csrf(client):
    _, csrf_token, user = register_and_login(client)
    assert "password_hash" not in user
    assert "app_pin_hash" not in user
    assert user["has_app_pin"] is True

    # Mutating call without CSRF token must be blocked with 403
    no_csrf = client.post(
        "/api/payments/send/prepare",
        json={"recipient_vpa": "shop@okicici", "amount": 100},
    )
    assert no_csrf.status_code == 403

    # Valid CSRF passes
    ok = client.post(
        "/api/payments/send/prepare",
        headers=auth_headers(csrf_token),
        json={"recipient_vpa": "shop@okicici", "amount": 100},
    )
    assert ok.status_code == 200


def test_rejects_upi_pin_fields_everywhere(client):
    _, csrf_token, _ = register_and_login(client)

    res1 = client.post(
        "/api/auth/register",
        json={
            "username": "baduser",
            "full_name": "Bad User",
            "password": "StrongPassword!123",
            "upi_pin": "1234",
        },
    )
    assert res1.status_code == 400
    assert "UPI PIN" in res1.get_json()["error"]

    res2 = client.post(
        "/api/payments/send/prepare",
        headers=auth_headers(csrf_token),
        json={"recipient_vpa": "shop@okicici", "amount": 100, "upi_pin": "9999"},
    )
    assert res2.status_code == 400
    assert "UPI PIN" in res2.get_json()["error"]


def test_enforces_20000_rupee_transaction_limit(client):
    _, csrf_token, _ = register_and_login(client)

    # Exactly ₹20,000 is allowed to prepare
    ok_res = client.post(
        "/api/payments/send/prepare",
        headers=auth_headers(csrf_token),
        json={
            "recipient_name": "Vendor",
            "recipient_vpa": "vendor@okicici",
            "amount": "20000",
        },
    )
    assert ok_res.status_code == 200
    assert ok_res.get_json()["amount_inr"] == "20000.00"

    # ₹20,001 must be blocked with exact required message
    blocked_res = client.post(
        "/api/payments/send/prepare",
        headers=auth_headers(csrf_token),
        json={
            "recipient_name": "Vendor",
            "recipient_vpa": "vendor@okicici",
            "amount": "20001",
        },
    )
    assert blocked_res.status_code == 400
    body = blocked_res.get_json()
    assert body["blocked"] is True
    assert body["error"] == "Maximum transaction limit is ₹20,000."

    # Verify blocked record appears in history and notifications
    hist = client.get("/api/payments/history").get_json()["transactions"]
    assert any(tx["status"] == "BLOCKED" for tx in hist)

    notifs = client.get("/api/notifications").get_json()["notifications"]
    assert any("Maximum transaction limit is ₹20,000." in n["message"] for n in notifs)


def test_explicit_confirmation_pin_and_duplicate_prevention(client):
    _, csrf_token, _ = register_and_login(client, app_pin="4829")

    prep = client.post(
        "/api/payments/send/prepare",
        headers=auth_headers(csrf_token),
        json={
            "recipient_name": "Priya",
            "recipient_vpa": "priya@oksbi",
            "amount": "500",
            "note": "Lunch",
        },
    ).get_json()

    idem = new_idempotency_key()

    # Without explicit_confirm=True -> rejected
    no_confirm = client.post(
        "/api/payments/send/confirm",
        headers=auth_headers(csrf_token),
        json={
            "intent_id": prep["intent_id"],
            "confirm_token": prep["confirm_token"],
            "idempotency_key": idem,
            "explicit_confirm": False,
            "auth_method": "PIN",
            "app_pin": "4829",
        },
    )
    assert no_confirm.status_code == 400

    # Wrong PIN -> rejected
    bad_pin = client.post(
        "/api/payments/send/confirm",
        headers=auth_headers(csrf_token),
        json={
            "intent_id": prep["intent_id"],
            "confirm_token": prep["confirm_token"],
            "idempotency_key": idem,
            "explicit_confirm": True,
            "auth_method": "PIN",
            "app_pin": "0000",
        },
    )
    assert bad_pin.status_code == 401

    # Valid confirmation -> creates PENDING_PROVIDER (never fakes SUCCESS without provider!)
    ok_confirm = client.post(
        "/api/payments/send/confirm",
        headers=auth_headers(csrf_token),
        json={
            "intent_id": prep["intent_id"],
            "confirm_token": prep["confirm_token"],
            "idempotency_key": idem,
            "explicit_confirm": True,
            "auth_method": "PIN",
            "app_pin": "4829",
        },
    )
    assert ok_confirm.status_code == 200
    tx = ok_confirm.get_json()["transaction"]
    assert tx["status"] == "PENDING_PROVIDER"
    assert tx["provider"] == "UPI_INTENT"
    assert tx["upi_uri"].startswith("upi://pay?")
    assert tx["confirmed_via"] == "PIN"

    # Re-submitting same idempotency_key prevents duplicate transaction
    dup_confirm = client.post(
        "/api/payments/send/confirm",
        headers=auth_headers(csrf_token),
        json={
            "intent_id": prep["intent_id"],
            "confirm_token": prep["confirm_token"],
            "idempotency_key": idem,
            "explicit_confirm": True,
            "auth_method": "PIN",
            "app_pin": "4829",
        },
    )
    assert dup_confirm.status_code == 200
    dup_body = dup_confirm.get_json()
    assert dup_body["duplicate_prevented"] is True
    assert dup_body["transaction"]["tx_id"] == tx["tx_id"]


def test_webauthn_origin_does_not_trust_arbitrary_header():
    from app.webauthn_helper import resolve_rp_and_origins

    rp_id, origins = resolve_rp_and_origins(
        {"WEBAUTHN_RP_ID": "localhost", "WEBAUTHN_ORIGIN": "http://127.0.0.1:5000"},
        request_host="localhost:5000",
        request_origin="https://evil.example.com",
    )
    assert rp_id == "localhost"
    assert "https://evil.example.com" not in origins
    assert "http://127.0.0.1:5000" in origins
    assert "http://localhost:5000" in origins


def test_password_confirmation_enforces_lockout(client):
    _, csrf_token, _ = register_and_login(client, username="pwlock", app_pin="")

    prep = client.post(
        "/api/payments/send/prepare",
        headers=auth_headers(csrf_token),
        json={"recipient_vpa": "shop@okicici", "amount": "100"},
    ).get_json()

    for _ in range(5):
        bad = client.post(
            "/api/payments/send/confirm",
            headers=auth_headers(csrf_token),
            json={
                "intent_id": prep["intent_id"],
                "confirm_token": prep["confirm_token"],
                "idempotency_key": new_idempotency_key(),
                "explicit_confirm": True,
                "auth_method": "PASSWORD",
                "password": "WrongPassword!",
            },
        )
        assert bad.status_code == 401

    locked = client.post(
        "/api/payments/send/confirm",
        headers=auth_headers(csrf_token),
        json={
            "intent_id": prep["intent_id"],
            "confirm_token": prep["confirm_token"],
            "idempotency_key": new_idempotency_key(),
            "explicit_confirm": True,
            "auth_method": "PASSWORD",
            "password": "StrongPassword!123",
        },
    )
    assert locked.status_code == 429


def test_intent_cannot_be_reused_with_different_idempotency_key(client):
    _, csrf_token, _ = register_and_login(client, username="reuseuser", app_pin="4829")

    prep = client.post(
        "/api/payments/send/prepare",
        headers=auth_headers(csrf_token),
        json={"recipient_vpa": "shop@okicici", "amount": "100"},
    ).get_json()

    first = client.post(
        "/api/payments/send/confirm",
        headers=auth_headers(csrf_token),
        json={
            "intent_id": prep["intent_id"],
            "confirm_token": prep["confirm_token"],
            "idempotency_key": new_idempotency_key(),
            "explicit_confirm": True,
            "auth_method": "PIN",
            "app_pin": "4829",
        },
    )
    assert first.status_code == 200

    second = client.post(
        "/api/payments/send/confirm",
        headers=auth_headers(csrf_token),
        json={
            "intent_id": prep["intent_id"],
            "confirm_token": prep["confirm_token"],
            "idempotency_key": new_idempotency_key(),
            "explicit_confirm": True,
            "auth_method": "PIN",
            "app_pin": "4829",
        },
    )
    assert second.status_code == 409
