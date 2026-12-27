"""Shared pytest fixtures for MY PERSONAL AI PAYMENT AGENT."""

from __future__ import annotations

import uuid

import pytest

from app import create_app


@pytest.fixture
def app(tmp_path):
    db_file = tmp_path / "test_payment_agent.db"
    application = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(db_file),
            "SECRET_KEY": "test-secret-key-for-pytest-only",
            "OPENAI_API_KEY": "",
            "RAZORPAY_KEY_ID": "",
            "RAZORPAY_KEY_SECRET": "",
            "RAZORPAY_WEBHOOK_SECRET": "",
            "RAZORPAYX_ACCOUNT_NUMBER": "",
            "RATELIMIT_ENABLED": False,
        }
    )
    return application


@pytest.fixture
def client(app):
    return app.test_client()


def register_and_login(client, username="arjun", upi_vpa="arjun@okaxis", app_pin="4829"):
    res = client.post(
        "/api/auth/register",
        json={
            "username": username,
            "full_name": "Arjun S",
            "upi_vpa": upi_vpa,
            "password": "StrongPassword!123",
            "app_pin": app_pin,
            "preferred_language": "en",
        },
    )
    assert res.status_code == 201, res.get_json()
    data = res.get_json()
    return {"Cookie": ""}, data["csrf_token"], data["user"]


def auth_headers(csrf_token: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf_token}


def new_idempotency_key() -> str:
    return str(uuid.uuid4())
