"""Tests for transaction receipts (with IDOR guard) and rate limiting."""

from __future__ import annotations

from app.rate_limit import reset_rate_limits
from tests.conftest import auth_headers, new_idempotency_key, register_and_login


def test_receipt_owner_access_and_idor_blocked(app, client):
    _, csrf_a, _ = register_and_login(client, username="alice", upi_vpa="alice@okaxis", app_pin="1234")
    prep = client.post(
        "/api/payments/send/prepare",
        headers=auth_headers(csrf_a),
        json={"recipient_name": "Shop", "recipient_vpa": "shop@okicici", "amount": "250", "note": "Tea"},
    ).get_json()
    confirm = client.post(
        "/api/payments/send/confirm",
        headers=auth_headers(csrf_a),
        json={
            "intent_id": prep["intent_id"],
            "confirm_token": prep["confirm_token"],
            "idempotency_key": new_idempotency_key(),
            "explicit_confirm": True,
            "auth_method": "PIN",
            "app_pin": "1234",
        },
    )
    assert confirm.status_code == 200
    tx_id = confirm.get_json()["transaction"]["tx_id"]

    # Owner can view printable receipt
    r_ok = client.get(f"/api/payments/receipt/{tx_id}")
    assert r_ok.status_code == 200
    assert tx_id.encode() in r_ok.data
    assert b"SANDBOX / DEMO NOTICE" in r_ok.data
    assert b"receipt.js" in r_ok.data

    # Another user must NOT view Alice's receipt (IDOR guard)
    client_b = app.test_client()
    register_and_login(client_b, username="bob", upi_vpa="bob@okaxis", app_pin="5678")
    r_idor = client_b.get(f"/api/payments/receipt/{tx_id}")
    assert r_idor.status_code == 404


def test_login_rate_limit_blocks_excess_requests(app, client):
    reset_rate_limits()
    app.config["RATELIMIT_ENABLED"] = True
    try:
        statuses = []
        for _ in range(16):
            res = client.post(
                "/api/auth/login",
                json={"username": "nobody", "password": "WrongPassword!"},
            )
            statuses.append(res.status_code)
        assert 429 in statuses
    finally:
        app.config["RATELIMIT_ENABLED"] = False
        reset_rate_limits()
