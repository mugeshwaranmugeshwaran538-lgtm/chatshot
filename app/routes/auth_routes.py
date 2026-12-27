"""Authentication, App Lock PIN, Profile, and WebAuthn Biometric routes."""

from __future__ import annotations

import json
import re
import sqlite3

from flask import Blueprint, current_app, g, jsonify, request, session

from app.config import SUPPORTED_LANGUAGES
from app.db import get_db
from app.payment_provider import PaymentGateway
from app.rate_limit import rate_limit
from app.security import (
    ValidationError,
    compute_lockout_timestamp,
    ensure_csrf_token,
    hash_app_pin,
    hash_password,
    is_locked_out,
    login_required,
    reject_upi_pin_fields,
    serialize_user,
    utc_now_iso,
    verify_app_pin,
    verify_password,
)
from app.upi_utils import validate_upi_vpa
from app.webauthn_helper import (
    create_authentication_options,
    create_registration_options,
    resolve_rp_and_origins,
    verify_authentication,
    verify_registration,
)

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,32}$")


@auth_bp.route("/me", methods=["GET"])
def get_me():
    csrf_token = ensure_csrf_token()
    gateway = PaymentGateway(current_app.config)
    user_id = session.get("user_id")
    if not user_id:
        return jsonify(
            {
                "authenticated": False,
                "user": None,
                "csrf_token": csrf_token,
                "provider_status": gateway.status_summary(),
                "webauthn_credentials_count": 0,
            }
        )

    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        session.clear()
        return jsonify(
            {
                "authenticated": False,
                "user": None,
                "csrf_token": ensure_csrf_token(),
                "provider_status": gateway.status_summary(),
                "webauthn_credentials_count": 0,
            }
        )

    cred_count = db.execute(
        "SELECT COUNT(*) AS c FROM webauthn_credentials WHERE user_id = ?",
        (user["id"],),
    ).fetchone()["c"]

    return jsonify(
        {
            "authenticated": True,
            "user": serialize_user(user),
            "csrf_token": csrf_token,
            "provider_status": gateway.status_summary(),
            "webauthn_credentials_count": int(cred_count),
        }
    )


@auth_bp.route("/register", methods=["POST"])
@rate_limit("auth_register", max_requests=10, window_seconds=3600)
def register():
    data = request.get_json(silent=True) or {}
    try:
        reject_upi_pin_fields(data)
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    username = str(data.get("username") or "").strip().lower()
    full_name = str(data.get("full_name") or "").strip()
    password = str(data.get("password") or "")
    upi_vpa_raw = str(data.get("upi_vpa") or "").strip()
    app_pin_raw = str(data.get("app_pin") or "").strip()
    preferred_lang = str(data.get("preferred_language") or "en").strip().lower()
    if preferred_lang not in SUPPORTED_LANGUAGES:
        preferred_lang = "en"

    if not USERNAME_RE.match(username):
        return jsonify({"error": "Username must be 3–32 characters (letters, numbers, _, ., -)."}), 400
    if len(full_name) < 2 or len(full_name) > 80:
        return jsonify({"error": "Full name must be between 2 and 80 characters."}), 400
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters long."}), 400

    try:
        upi_vpa = validate_upi_vpa(upi_vpa_raw) if upi_vpa_raw else None
        app_pin_hash = hash_app_pin(app_pin_raw) if app_pin_raw else None
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    db = get_db()
    now = utc_now_iso()
    try:
        cur = db.execute(
            """
            INSERT INTO users (
                username, full_name, upi_vpa, password_hash, app_pin_hash,
                preferred_language, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                username,
                full_name,
                upi_vpa,
                hash_password(password),
                app_pin_hash,
                preferred_lang,
                now,
            ),
        )
        db.commit()
    except sqlite3.IntegrityError:
        return jsonify({"error": "Username is already taken."}), 409

    user = db.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
    session.clear()
    session.permanent = True
    session["user_id"] = user["id"]
    csrf_token = ensure_csrf_token()
    return jsonify({"user": serialize_user(user), "csrf_token": csrf_token}), 201


@auth_bp.route("/login", methods=["POST"])
@rate_limit("auth_login", max_requests=15, window_seconds=60)
def login():
    data = request.get_json(silent=True) or {}
    try:
        reject_upi_pin_fields(data)
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    username = str(data.get("username") or "").strip().lower()
    password = str(data.get("password") or "")
    if not username or not password:
        return jsonify({"error": "Username and password are required."}), 400

    db = get_db()
    user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if user is None:
        return jsonify({"error": "Invalid username or password."}), 401

    locked, remaining = is_locked_out(user["login_locked_until"])
    if locked:
        return jsonify({"error": f"Account temporarily locked. Try again in {remaining}s."}), 429

    if not verify_password(user["password_hash"], password):
        attempts = int(user["login_failed_attempts"]) + 1
        locked_until = (
            compute_lockout_timestamp(current_app.config["LOCKOUT_MINUTES"])
            if attempts >= current_app.config["MAX_PIN_ATTEMPTS"]
            else None
        )
        db.execute(
            "UPDATE users SET login_failed_attempts = ?, login_locked_until = ? WHERE id = ?",
            (attempts, locked_until, user["id"]),
        )
        db.commit()
        return jsonify({"error": "Invalid username or password."}), 401

    db.execute(
        "UPDATE users SET login_failed_attempts = 0, login_locked_until = NULL WHERE id = ?",
        (user["id"],),
    )
    db.commit()

    session.clear()
    session.permanent = True
    session["user_id"] = user["id"]
    csrf_token = ensure_csrf_token()
    return jsonify({"user": serialize_user(user), "csrf_token": csrf_token})


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    return jsonify({"ok": True})


@auth_bp.route("/profile", methods=["POST"])
@login_required
def update_profile():
    data = request.get_json(silent=True) or {}
    try:
        reject_upi_pin_fields(data)
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    user = g.current_user
    full_name = str(data.get("full_name") or user["full_name"]).strip()
    if len(full_name) < 2 or len(full_name) > 80:
        return jsonify({"error": "Full name must be 2–80 characters."}), 400

    upi_vpa_raw = (
        str(data["upi_vpa"]).strip()
        if "upi_vpa" in data
        else (user["upi_vpa"] or "")
    )
    try:
        upi_vpa = validate_upi_vpa(upi_vpa_raw) if upi_vpa_raw else None
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    lang = str(data.get("preferred_language") or user["preferred_language"] or "en").strip().lower()
    if lang not in SUPPORTED_LANGUAGES:
        lang = "en"

    db = get_db()
    db.execute(
        "UPDATE users SET full_name = ?, upi_vpa = ?, preferred_language = ? WHERE id = ?",
        (full_name, upi_vpa, lang, user["id"]),
    )
    db.commit()
    updated = db.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
    return jsonify({"user": serialize_user(updated)})


@auth_bp.route("/pin/setup", methods=["POST"])
@login_required
def setup_app_pin():
    data = request.get_json(silent=True) or {}
    try:
        reject_upi_pin_fields(data)
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    password = str(data.get("password") or "")
    new_pin = str(data.get("app_pin") or "").strip()
    user = g.current_user

    if not verify_password(user["password_hash"], password):
        return jsonify({"error": "Account password verification failed."}), 401

    try:
        pin_hash = hash_app_pin(new_pin)
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    db = get_db()
    db.execute(
        """
        UPDATE users
        SET app_pin_hash = ?, pin_failed_attempts = 0, pin_locked_until = NULL
        WHERE id = ?
        """,
        (pin_hash, user["id"]),
    )
    db.commit()
    updated = db.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
    return jsonify({"user": serialize_user(updated)})


@auth_bp.route("/pin/verify", methods=["POST"])
@login_required
def verify_pin_route():
    data = request.get_json(silent=True) or {}
    try:
        reject_upi_pin_fields(data)
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    user = g.current_user
    if not user["app_pin_hash"]:
        return jsonify({"error": "App Lock PIN is not configured."}), 400

    locked, remaining = is_locked_out(user["pin_locked_until"])
    if locked:
        return jsonify({"error": f"App PIN locked. Retry in {remaining}s."}), 429

    pin = str(data.get("app_pin") or "").strip()
    db = get_db()
    if not verify_app_pin(user["app_pin_hash"], pin):
        attempts = int(user["pin_failed_attempts"]) + 1
        locked_until = (
            compute_lockout_timestamp(current_app.config["LOCKOUT_MINUTES"])
            if attempts >= current_app.config["MAX_PIN_ATTEMPTS"]
            else None
        )
        db.execute(
            "UPDATE users SET pin_failed_attempts = ?, pin_locked_until = ? WHERE id = ?",
            (attempts, locked_until, user["id"]),
        )
        db.commit()
        return jsonify({"verified": False, "error": "Incorrect App Lock PIN."}), 401

    db.execute(
        "UPDATE users SET pin_failed_attempts = 0, pin_locked_until = NULL WHERE id = ?",
        (user["id"],),
    )
    db.commit()
    return jsonify({"verified": True})


@auth_bp.route("/webauthn/register/options", methods=["POST"])
@login_required
def webauthn_register_options():
    user = g.current_user
    db = get_db()
    rows = db.execute(
        "SELECT credential_id FROM webauthn_credentials WHERE user_id = ?",
        (user["id"],),
    ).fetchall()
    existing_ids = [r["credential_id"] for r in rows]
    rp_id, _ = resolve_rp_and_origins(
        current_app.config, request.host, request.headers.get("Origin")
    )
    options_json, challenge = create_registration_options(
        rp_id=rp_id,
        rp_name=current_app.config["WEBAUTHN_RP_NAME"],
        user_id=user["id"],
        username=user["username"],
        full_name=user["full_name"],
        existing_credential_ids=existing_ids,
    )
    session["webauthn_reg_challenge"] = challenge
    return jsonify(options_json)


@auth_bp.route("/webauthn/register/verify", methods=["POST"])
@login_required
def webauthn_register_verify():
    challenge = session.pop("webauthn_reg_challenge", None)
    if not challenge:
        return jsonify({"error": "No pending biometric registration challenge."}), 400

    credential_payload = request.get_json(silent=True) or {}
    rp_id, origins = resolve_rp_and_origins(
        current_app.config, request.host, request.headers.get("Origin")
    )
    try:
        verified = verify_registration(
            credential_payload=credential_payload,
            expected_challenge_b64url=challenge,
            rp_id=rp_id,
            expected_origins=origins,
        )
    except Exception as exc:
        return jsonify({"error": f"Biometric registration failed: {exc}"}), 400

    transports = credential_payload.get("response", {}).get("transports") or []
    db = get_db()
    db.execute(
        """
        INSERT INTO webauthn_credentials (
            user_id, credential_id, public_key, sign_count, device_name, transports, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            g.current_user["id"],
            verified["credential_id"],
            verified["public_key"],
            verified["sign_count"],
            "Browser Passkey",
            json.dumps(transports),
            utc_now_iso(),
        ),
    )
    db.commit()
    return jsonify({"registered": True, "message": "Biometric passkey registered!"})


@auth_bp.route("/webauthn/authenticate/options", methods=["POST"])
def webauthn_auth_options():
    data = request.get_json(silent=True) or {}
    db = get_db()

    user_id = session.get("user_id")
    if user_id:
        user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    else:
        username = str(data.get("username") or "").strip().lower()
        if not username:
            return jsonify({"error": "Username is required for biometric sign-in."}), 400
        user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

    if user is None:
        return jsonify({"error": "User not found."}), 404

    creds = db.execute(
        "SELECT credential_id FROM webauthn_credentials WHERE user_id = ?",
        (user["id"],),
    ).fetchall()
    if not creds:
        return jsonify({"error": "No biometric passkey registered for this account."}), 404

    rp_id, _ = resolve_rp_and_origins(
        current_app.config, request.host, request.headers.get("Origin")
    )
    options_json, challenge = create_authentication_options(
        rp_id=rp_id,
        credential_ids=[c["credential_id"] for c in creds],
    )
    session["webauthn_auth_challenge"] = challenge
    session["webauthn_auth_user_id"] = user["id"]
    return jsonify(options_json)


@auth_bp.route("/webauthn/authenticate/verify", methods=["POST"])
def webauthn_auth_verify():
    challenge = session.pop("webauthn_auth_challenge", None)
    auth_user_id = session.pop("webauthn_auth_user_id", None)
    if not challenge or not auth_user_id:
        return jsonify({"error": "No pending biometric challenge."}), 400

    credential_payload = request.get_json(silent=True) or {}
    cred_id = str(credential_payload.get("id") or "")
    db = get_db()
    cred_row = db.execute(
        "SELECT * FROM webauthn_credentials WHERE credential_id = ? AND user_id = ?",
        (cred_id, auth_user_id),
    ).fetchone()
    if cred_row is None:
        return jsonify({"error": "Passkey credential not found."}), 404

    rp_id, origins = resolve_rp_and_origins(
        current_app.config, request.host, request.headers.get("Origin")
    )
    try:
        new_sign_count = verify_authentication(
            credential_payload=credential_payload,
            expected_challenge_b64url=challenge,
            rp_id=rp_id,
            expected_origins=origins,
            stored_public_key_b64url=cred_row["public_key"],
            current_sign_count=int(cred_row["sign_count"]),
        )
    except Exception as exc:
        return jsonify({"error": f"Biometric verification failed: {exc}"}), 401

    db.execute(
        "UPDATE webauthn_credentials SET sign_count = ? WHERE id = ?",
        (new_sign_count, cred_row["id"]),
    )
    db.commit()

    user = db.execute("SELECT * FROM users WHERE id = ?", (auth_user_id,)).fetchone()
    session.clear()
    session.permanent = True
    session["user_id"] = user["id"]
    session["biometric_step_up_at"] = utc_now_iso()
    session["biometric_step_up_user_id"] = user["id"]
    csrf_token = ensure_csrf_token()
    return jsonify({"verified": True, "user": serialize_user(user), "csrf_token": csrf_token})
