"""Tests for Aadhaar demo format/Verhoeff check and IFSC lookup routes."""

from __future__ import annotations

from tests.conftest import auth_headers, register_and_login


def test_aadhaar_demo_check_valid_and_invalid(client):
    _, csrf_token, _ = register_and_login(client, username="kycuser")

    # Rejects invalid format (starts with 1 / too short)
    bad_fmt = client.post(
        "/api/verify/aadhaar",
        headers=auth_headers(csrf_token),
        json={"aadhaar_number": "12345678901"},
    )
    assert bad_fmt.status_code == 400
    assert bad_fmt.get_json()["valid"] is False

    # Rejects bad Verhoeff checksum
    bad_chk = client.post(
        "/api/verify/aadhaar",
        headers=auth_headers(csrf_token),
        json={"aadhaar_number": "234567890123"},
    )
    assert bad_chk.status_code == 400
    assert "checksum" in bad_chk.get_json()["error"].lower()

    # Accepts valid 12-digit Verhoeff number (masked only, never stored)
    # 23456789012 + Verhoeff check digit
    from app.routes.verify_routes import _verhoeff_valid

    valid_num = next(
        f"23456789012{d}" for d in range(10) if _verhoeff_valid(f"23456789012{d}")
    )
    ok = client.post(
        "/api/verify/aadhaar",
        headers=auth_headers(csrf_token),
        json={"aadhaar_number": valid_num},
    )
    assert ok.status_code == 200
    body = ok.get_json()
    assert body["valid"] is True
    assert body["stored"] is False
    assert body["demo_only"] is True
    assert body["masked_aadhaar"].startswith("XXXX-XXXX-")
    assert valid_num not in str(body)


def test_ifsc_verify_format_and_lookup(client, monkeypatch):
    _, csrf_token, _ = register_and_login(client, username="ifscuser")

    bad = client.post(
        "/api/verify/ifsc",
        headers=auth_headers(csrf_token),
        json={"ifsc_code": "BAD123"},
    )
    assert bad.status_code == 400

    class DummyResp:
        status_code = 200
        ok = True

        @staticmethod
        def json():
            return {
                "IFSC": "SBIN0000300",
                "BANK": "State Bank of India",
                "BRANCH": "MUMBAI MAIN",
                "CITY": "MUMBAI",
                "DISTRICT": "GREATER BOMBAY",
                "STATE": "MAHARASHTRA",
            }

    monkeypatch.setattr("app.routes.verify_routes.requests.get", lambda *a, **kw: DummyResp())
    ok = client.post(
        "/api/verify/ifsc",
        headers=auth_headers(csrf_token),
        json={"ifsc_code": "sbin0000300"},
    )
    assert ok.status_code == 200
    body = ok.get_json()
    assert body["valid"] is True
    assert body["lookup_ok"] is True
    assert body["bank"] == "State Bank of India"
    assert body["ifsc"] == "SBIN0000300"
