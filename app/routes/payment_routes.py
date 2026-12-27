"""Payment routes: two-step Send Money, Receive Money (Razorpay Sandbox + UPI), History, and Webhooks."""

from __future__ import annotations

import json
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, g, jsonify, render_template, request, session

from app.config import LIMIT_EXCEEDED_MESSAGE, MAX_TRANSACTION_AMOUNT_PAISE
from app.db import get_db
from app.payment_provider import PaymentGateway, PaymentProviderError
from app.rate_limit import rate_limit
from app.security import (
    TransactionLimitError,
    ValidationError,
    compute_lockout_timestamp,
    format_inr_from_paise,
    hash_token,
    is_locked_out,
    login_required,
    parse_and_validate_amount,
    parse_iso,
    reject_upi_pin_fields,
    utc_now_iso,
    verify_app_pin,
    verify_password,
    verify_token,
)
from app.upi_utils import generate_qr_data_url, validate_upi_vpa

payment_bp = Blueprint("payments", __name__, url_prefix="/api/payments")


def _serialize_transaction(row) -> dict:
    return {
        "tx_id": row["tx_id"],
        "direction": row["direction"],
        "counterparty_name": row["counterparty_name"] or "",
        "counterparty_vpa": row["counterparty_vpa"] or "",
        "amount_paise": int(row["amount_paise"]),
        "amount_inr": format_inr_from_paise(int(row["amount_paise"])),
        "currency": row["currency"],
        "note": row["note"] or "",
        "provider": row["provider"],
        "provider_order_id": row["provider_order_id"],
        "provider_payment_id": row["provider_payment_id"],
        "provider_payout_id": row["provider_payout_id"],
        "upi_uri": row["upi_uri"],
        "status": row["status"],
        "status_reason": row["status_reason"] or "",
        "confirmed_via": row["confirmed_via"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _create_notification(db, user_id: int, tx_id: str | None, title: str, message: str, level: str = "info") -> None:
    db.execute(
        """
        INSERT INTO notifications (user_id, tx_id, title, message, level, is_read, created_at)
        VALUES (?, ?, ?, ?, ?, 0, ?)
        """,
        (user_id, tx_id, title, message, level, utc_now_iso()),
    )


@payment_bp.route("/summary", methods=["GET"])
@login_required
def payment_summary():
    db = get_db()
    user_id = g.current_user["id"]
    agg = db.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN direction='SENT' AND status='SUCCESS' THEN amount_paise ELSE 0 END), 0) AS sent_paise,
            COALESCE(SUM(CASE WHEN direction='RECEIVED' AND status='SUCCESS' THEN amount_paise ELSE 0 END), 0) AS recv_paise,
            SUM(CASE WHEN direction='SENT' AND status='SUCCESS' THEN 1 ELSE 0 END) AS sent_count,
            SUM(CASE WHEN direction='RECEIVED' AND status='SUCCESS' THEN 1 ELSE 0 END) AS recv_count,
            SUM(CASE WHEN status IN ('PENDING_PROVIDER', 'PROCESSING', 'CREATED') THEN 1 ELSE 0 END) AS pending_count,
            COUNT(*) AS total_count
        FROM transactions
        WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()

    sent_paise = int(agg["sent_paise"] or 0)
    recv_paise = int(agg["recv_paise"] or 0)
    net_paise = recv_paise - sent_paise
    gateway = PaymentGateway(current_app.config)

    return jsonify(
        {
            "total_sent_inr": format_inr_from_paise(sent_paise),
            "total_received_inr": format_inr_from_paise(recv_paise),
            "tracked_net_balance_inr": format_inr_from_paise(net_paise),
            "sent_count": int(agg["sent_count"] or 0),
            "received_count": int(agg["recv_count"] or 0),
            "pending_count": int(agg["pending_count"] or 0),
            "total_count": int(agg["total_count"] or 0),
            "max_limit_inr": "20000.00",
            "provider_status": gateway.status_summary(),
        }
    )


@payment_bp.route("/history", methods=["GET"])
@login_required
def payment_history():
    direction = (request.args.get("direction") or "").strip().upper()
    status = (request.args.get("status") or "").strip().upper()
    query_text = (request.args.get("q") or "").strip()

    sql = "SELECT * FROM transactions WHERE user_id = ?"
    params: list = [g.current_user["id"]]

    if direction in {"SENT", "RECEIVED"}:
        sql += " AND direction = ?"
        params.append(direction)
    if status:
        sql += " AND status = ?"
        params.append(status)
    if query_text:
        like = f"%{query_text}%"
        sql += " AND (tx_id LIKE ? OR counterparty_name LIKE ? OR counterparty_vpa LIKE ? OR note LIKE ?)"
        params.extend([like, like, like, like])

    sql += " ORDER BY created_at DESC, id DESC LIMIT 100"
    rows = get_db().execute(sql, params).fetchall()
    return jsonify({"transactions": [_serialize_transaction(r) for r in rows]})


@payment_bp.route("/receipt/<tx_id>", methods=["GET"])
@login_required
def transaction_receipt(tx_id: str):
    """Return a clean printable HTML/PDF-saveable receipt for the owning user only (IDOR-safe)."""
    db = get_db()
    row = db.execute(
        "SELECT * FROM transactions WHERE tx_id = ? AND user_id = ?",
        (tx_id.strip(), g.current_user["id"]),
    ).fetchone()
    if row is None:
        return jsonify({"error": "Receipt not found."}), 404

    tx = _serialize_transaction(row)
    return render_template(
        "receipt.html",
        tx=tx,
        user={
            "full_name": g.current_user["full_name"],
            "upi_vpa": g.current_user["upi_vpa"] or "Not set",
        },
    )


@payment_bp.route("/send/prepare", methods=["POST"])
@rate_limit("send_prepare", max_requests=20, window_seconds=60)
@login_required
def prepare_send_payment():
    """Step 1 of Send Money: validate recipient + ₹20,000 limit and issue preview intent."""
    data = request.get_json(silent=True) or {}
    try:
        reject_upi_pin_fields(data)
        recipient_vpa = validate_upi_vpa(data.get("recipient_vpa", ""))
        recipient_name = str(data.get("recipient_name") or "").strip() or recipient_vpa
        note = str(data.get("note") or "").strip()[:80]
        source = str(data.get("source") or "MANUAL").strip().upper()
        if source not in {"MANUAL", "QR_SCAN", "VOICE", "AI_CHAT"}:
            source = "MANUAL"

        amount_inr, amount_paise = parse_and_validate_amount(data.get("amount"))
    except TransactionLimitError as exc:
        db = get_db()
        now = utc_now_iso()
        blocked_tx_id = f"TX-BLK-{uuid.uuid4().hex[:8].upper()}"
        db.execute(
            """
            INSERT INTO transactions (
                tx_id, user_id, idempotency_key, direction, counterparty_name,
                counterparty_vpa, amount_paise, currency, note, provider,
                status, status_reason, confirmed_via, created_at, updated_at
            )
            VALUES (?, ?, ?, 'SENT', ?, ?, ?, 'INR', ?, 'SYSTEM_GUARD', 'BLOCKED', ?, 'NONE', ?, ?)
            """,
            (
                blocked_tx_id,
                g.current_user["id"],
                f"blocked-{uuid.uuid4().hex}",
                str(data.get("recipient_name") or data.get("recipient_vpa") or "Unknown")[:80],
                str(data.get("recipient_vpa") or "")[:80],
                MAX_TRANSACTION_AMOUNT_PAISE + 100,
                "Blocked over-limit attempt",
                LIMIT_EXCEEDED_MESSAGE,
                now,
                now,
            ),
        )
        _create_notification(
            db,
            g.current_user["id"],
            blocked_tx_id,
            "Transaction Blocked (Limit Exceeded)",
            LIMIT_EXCEEDED_MESSAGE,
            level="warning",
        )
        db.commit()
        return jsonify({"error": str(exc), "blocked": True}), 400
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    intent_id = f"INT-{uuid.uuid4().hex[:12].upper()}"
    confirm_token = secrets.token_urlsafe(24)
    now_dt = datetime.now(timezone.utc)
    expires_at = (
        now_dt + timedelta(seconds=current_app.config["INTENT_TTL_SECONDS"])
    ).isoformat()

    db = get_db()
    db.execute(
        """
        INSERT INTO payment_intents (
            intent_id, user_id, direction, recipient_name, recipient_vpa,
            amount_paise, note, source, confirm_token_hash, status, expires_at, created_at
        )
        VALUES (?, ?, 'SENT', ?, ?, ?, ?, ?, ?, 'PENDING_CONFIRMATION', ?, ?)
        """,
        (
            intent_id,
            g.current_user["id"],
            recipient_name[:80],
            recipient_vpa,
            amount_paise,
            note,
            source,
            hash_token(confirm_token),
            expires_at,
            now_dt.isoformat(),
        ),
    )
    db.commit()

    has_webauthn = bool(
        db.execute(
            "SELECT 1 FROM webauthn_credentials WHERE user_id = ? LIMIT 1",
            (g.current_user["id"],),
        ).fetchone()
    )

    return jsonify(
        {
            "intent_id": intent_id,
            "confirm_token": confirm_token,
            "suggested_idempotency_key": str(uuid.uuid4()),
            "recipient_name": recipient_name[:80],
            "recipient_vpa": recipient_vpa,
            "amount_inr": f"{amount_inr:.2f}",
            "amount_paise": amount_paise,
            "note": note,
            "source": source,
            "expires_at": expires_at,
            "has_app_pin": bool(g.current_user["app_pin_hash"]),
            "has_webauthn": has_webauthn,
        }
    )


@payment_bp.route("/send/cancel", methods=["POST"])
@login_required
def cancel_send_intent():
    data = request.get_json(silent=True) or {}
    intent_id = str(data.get("intent_id") or "").strip()
    if not intent_id:
        return jsonify({"error": "intent_id is required."}), 400
    db = get_db()
    db.execute(
        """
        UPDATE payment_intents
        SET status = 'CANCELLED'
        WHERE intent_id = ? AND user_id = ? AND status = 'PENDING_CONFIRMATION'
        """,
        (intent_id, g.current_user["id"]),
    )
    db.commit()
    return jsonify({"ok": True})


@payment_bp.route("/send/confirm", methods=["POST"])
@rate_limit("send_confirm", max_requests=15, window_seconds=60)
@login_required
def confirm_send_payment():
    """Step 2 of Send Money: verify explicit confirmation, step-up auth, idempotency, and limit."""
    data = request.get_json(silent=True) or {}
    try:
        reject_upi_pin_fields(data)
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    intent_id = str(data.get("intent_id") or "").strip()
    confirm_token = str(data.get("confirm_token") or "").strip()
    idempotency_key = str(data.get("idempotency_key") or "").strip()
    explicit_confirm = bool(data.get("explicit_confirm"))
    auth_method = str(data.get("auth_method") or "PIN").strip().upper()

    if not explicit_confirm:
        return jsonify({"error": "Explicit user confirmation is required before payment."}), 400
    if not intent_id or not confirm_token or not idempotency_key:
        return jsonify({"error": "intent_id, confirm_token, and idempotency_key are required."}), 400
    if len(idempotency_key) < 8 or len(idempotency_key) > 80:
        return jsonify({"error": "Invalid idempotency_key."}), 400

    db = get_db()
    user = g.current_user

    # 1. Duplicate-transaction guard via idempotency_key
    existing = db.execute(
        "SELECT * FROM transactions WHERE idempotency_key = ? AND user_id = ?",
        (idempotency_key, user["id"]),
    ).fetchone()
    if existing is not None:
        return jsonify(
            {
                "duplicate_prevented": True,
                "message": "Duplicate transaction prevented using idempotency key.",
                "transaction": _serialize_transaction(existing),
            }
        )

    # 2. Load & validate intent
    intent = db.execute(
        "SELECT * FROM payment_intents WHERE intent_id = ? AND user_id = ?",
        (intent_id, user["id"]),
    ).fetchone()
    if intent is None:
        return jsonify({"error": "Payment confirmation session not found."}), 404
    if intent["status"] != "PENDING_CONFIRMATION":
        return jsonify({"error": f"Payment intent is already {intent['status']}."}), 409

    expires_dt = parse_iso(intent["expires_at"])
    if expires_dt and expires_dt < datetime.now(timezone.utc):
        db.execute(
            "UPDATE payment_intents SET status = 'EXPIRED' WHERE intent_id = ?",
            (intent_id,),
        )
        db.commit()
        return jsonify({"error": "Confirmation session expired. Please prepare the payment again."}), 410

    if not verify_token(intent["confirm_token_hash"], confirm_token):
        return jsonify({"error": "Invalid confirmation token."}), 403

    # 3. Defense-in-depth ₹20,000 per-transaction & ₹50,000 daily limit enforcement
    amount_paise = int(intent["amount_paise"])
    if amount_paise > MAX_TRANSACTION_AMOUNT_PAISE:
        return jsonify({"error": LIMIT_EXCEEDED_MESSAGE, "blocked": True}), 400

    today_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    spent_today = db.execute(
        """
        SELECT COALESCE(SUM(amount_paise), 0) AS s
        FROM transactions
        WHERE user_id = ? AND direction = 'SENT'
          AND status IN ('SUCCESS', 'PROCESSING', 'PENDING_PROVIDER')
          AND created_at LIKE ?
        """,
        (user["id"], f"{today_prefix}%"),
    ).fetchone()["s"]
    max_daily = int(current_app.config.get("MAX_DAILY_AMOUNT_PAISE", 5_000_000))
    if int(spent_today) + amount_paise > max_daily:
        return jsonify({"error": "Daily spending limit of ₹50,000 exceeded.", "blocked": True}), 400

    # 4. Step-up authentication (App PIN, WebAuthn Biometric, or Account Password)
    confirmed_via = "NONE"
    if auth_method == "WEBAUTHN":
        step_up_at = parse_iso(session.get("biometric_step_up_at"))
        step_up_user = session.get("biometric_step_up_user_id")
        if (
            not step_up_at
            or step_up_user != user["id"]
            or (datetime.now(timezone.utc) - step_up_at).total_seconds() > 120
        ):
            return jsonify({"error": "Biometric verification expired or missing. Please verify again."}), 401
        session.pop("biometric_step_up_at", None)
        session.pop("biometric_step_up_user_id", None)
        confirmed_via = "WEBAUTHN"
    elif auth_method == "PIN" and user["app_pin_hash"]:
        locked, remaining = is_locked_out(user["pin_locked_until"])
        if locked:
            return jsonify({"error": f"App PIN locked due to too many attempts. Retry in {remaining}s."}), 429

        app_pin = str(data.get("app_pin") or "").strip()
        if not verify_app_pin(user["app_pin_hash"], app_pin):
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
            return jsonify({"error": "Incorrect App Lock PIN."}), 401

        db.execute(
            "UPDATE users SET pin_failed_attempts = 0, pin_locked_until = NULL WHERE id = ?",
            (user["id"],),
        )
        confirmed_via = "PIN"
    else:
        locked, remaining = is_locked_out(user["login_locked_until"])
        if locked:
            return jsonify({"error": f"Account temporarily locked due to too many failed attempts. Retry in {remaining}s."}), 429

        password = str(data.get("password") or "")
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
            return jsonify(
                {
                    "error": "Account password (or App PIN / Biometric) is required to confirm payment."
                }
            ), 401
        db.execute(
            "UPDATE users SET login_failed_attempts = 0, login_locked_until = NULL WHERE id = ?",
            (user["id"],),
        )
        confirmed_via = "PASSWORD"

    # 4b. Atomically claim the intent BEFORE calling the external payment provider
    # so concurrent requests cannot trigger duplicate payouts for the same intent.
    claim_cursor = db.execute(
        """
        UPDATE payment_intents
        SET status = 'PROCESSING'
        WHERE intent_id = ? AND user_id = ? AND status = 'PENDING_CONFIRMATION'
        """,
        (intent_id, user["id"]),
    )
    db.commit()
    if claim_cursor.rowcount != 1:
        return jsonify({"error": "Payment intent is already being processed or completed."}), 409

    # 5. Execute authorized provider call (RazorpayX Sandbox or signed UPI Intent URI)
    tx_id = f"TX-{uuid.uuid4().hex[:12].upper()}"
    gateway = PaymentGateway(current_app.config)
    try:
        result = gateway.execute_upi_send(
            tx_id=tx_id,
            idempotency_key=idempotency_key,
            recipient_name=intent["recipient_name"] or intent["recipient_vpa"],
            recipient_vpa=intent["recipient_vpa"],
            amount_paise=amount_paise,
            note=intent["note"] or "",
            sender_user=dict(user),
        )
    except TransactionLimitError as exc:
        return jsonify({"error": str(exc), "blocked": True}), 400
    except PaymentProviderError as exc:
        now = utc_now_iso()
        db.execute(
            """
            INSERT INTO transactions (
                tx_id, user_id, idempotency_key, intent_id, direction,
                counterparty_name, counterparty_vpa, amount_paise, currency,
                note, provider, status, status_reason, confirmed_via, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, 'SENT', ?, ?, ?, 'INR', ?, 'RAZORPAYX_SANDBOX', 'FAILED', ?, ?, ?, ?)
            """,
            (
                tx_id,
                user["id"],
                idempotency_key,
                intent_id,
                intent["recipient_name"],
                intent["recipient_vpa"],
                amount_paise,
                intent["note"],
                str(exc),
                confirmed_via,
                now,
                now,
            ),
        )
        db.execute(
            "UPDATE payment_intents SET status = 'CONFIRMED' WHERE intent_id = ?",
            (intent_id,),
        )
        _create_notification(
            db,
            user["id"],
            tx_id,
            "Payment Failed",
            f"₹{format_inr_from_paise(amount_paise)} to {intent['recipient_vpa']} failed: {exc}",
            level="error",
        )
        db.commit()
        row = db.execute("SELECT * FROM transactions WHERE tx_id = ?", (tx_id,)).fetchone()
        return jsonify({"error": str(exc), "transaction": _serialize_transaction(row)}), 502

    now = utc_now_iso()
    try:
        db.execute(
            """
            INSERT INTO transactions (
                tx_id, user_id, idempotency_key, intent_id, direction,
                counterparty_name, counterparty_vpa, amount_paise, currency,
                note, provider, provider_payout_id, upi_uri, status, status_reason,
                confirmed_via, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, 'SENT', ?, ?, ?, 'INR', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tx_id,
                user["id"],
                idempotency_key,
                intent_id,
                intent["recipient_name"],
                intent["recipient_vpa"],
                amount_paise,
                intent["note"],
                result["provider"],
                result.get("provider_payout_id"),
                result.get("upi_uri"),
                result["status"],
                result.get("status_reason", ""),
                confirmed_via,
                now,
                now,
            ),
        )
        db.execute(
            "UPDATE payment_intents SET status = 'CONFIRMED' WHERE intent_id = ?",
            (intent_id,),
        )
    except sqlite3.IntegrityError:
        db.rollback()
        existing = db.execute(
            "SELECT * FROM transactions WHERE idempotency_key = ? AND user_id = ?",
            (idempotency_key, user["id"]),
        ).fetchone()
        if existing:
            return jsonify(
                {
                    "duplicate_prevented": True,
                    "message": "Duplicate transaction prevented.",
                    "transaction": _serialize_transaction(existing),
                }
            )
        raise

    amt_fmt = format_inr_from_paise(amount_paise)
    notif_level = (
        "success"
        if result["status"] == "SUCCESS"
        else "error"
        if result["status"] == "FAILED"
        else "info"
    )
    _create_notification(
        db,
        user["id"],
        tx_id,
        f"Send Money: {result['status']}",
        f"₹{amt_fmt} to {intent['recipient_name']} ({intent['recipient_vpa']}) — {result.get('status_reason', '')}",
        level=notif_level,
    )
    db.commit()

    tx_row = db.execute("SELECT * FROM transactions WHERE tx_id = ?", (tx_id,)).fetchone()
    return jsonify(
        {
            "duplicate_prevented": False,
            "transaction": _serialize_transaction(tx_row),
        }
    )


@payment_bp.route("/receive/create", methods=["POST"])
@login_required
def create_receive_payment():
    """Create an authorized Razorpay Sandbox Order / UPI Request to receive money."""
    data = request.get_json(silent=True) or {}
    try:
        reject_upi_pin_fields(data)
        amount_inr, amount_paise = parse_and_validate_amount(data.get("amount"))
        payer_name = str(data.get("payer_name") or "").strip()[:80]
        payer_vpa_raw = str(data.get("payer_vpa") or "").strip()
        payer_vpa = validate_upi_vpa(payer_vpa_raw) if payer_vpa_raw else ""
        note = str(data.get("note") or "").strip()[:80]
    except (TransactionLimitError, ValidationError) as exc:
        return jsonify({"error": str(exc)}), 400

    user = g.current_user
    tx_id = f"TX-RCV-{uuid.uuid4().hex[:10].upper()}"
    idempotency_key = f"rcv-{uuid.uuid4().hex}"
    gateway = PaymentGateway(current_app.config)

    try:
        order_info = gateway.create_receive_order(
            tx_id=tx_id,
            amount_paise=amount_paise,
            note=note,
            receiver_vpa=(user["upi_vpa"] or "").strip() or None,
            receiver_name=user["full_name"],
        )
    except PaymentProviderError as exc:
        return jsonify({"error": str(exc)}), 502

    now = utc_now_iso()
    db = get_db()
    db.execute(
        """
        INSERT INTO transactions (
            tx_id, user_id, idempotency_key, direction, counterparty_name,
            counterparty_vpa, amount_paise, currency, note, provider,
            provider_order_id, upi_uri, status, status_reason, confirmed_via,
            created_at, updated_at
        )
        VALUES (?, ?, ?, 'RECEIVED', ?, ?, ?, 'INR', ?, ?, ?, ?, ?, ?, 'NONE', ?, ?)
        """,
        (
            tx_id,
            user["id"],
            idempotency_key,
            payer_name or "Awaiting Payer",
            payer_vpa,
            amount_paise,
            note,
            order_info["provider"],
            order_info.get("order_id"),
            order_info.get("upi_uri"),
            order_info["status"],
            order_info["message"],
            now,
            now,
        ),
    )
    _create_notification(
        db,
        user["id"],
        tx_id,
        "Receive Request Created",
        f"Payment request for ₹{amount_inr:.2f} ({order_info['provider']}) is ready.",
        level="info",
    )
    db.commit()

    qr_data_url = (
        generate_qr_data_url(order_info["upi_uri"]) if order_info.get("upi_uri") else None
    )
    tx_row = db.execute("SELECT * FROM transactions WHERE tx_id = ?", (tx_id,)).fetchone()
    return jsonify(
        {
            "transaction": _serialize_transaction(tx_row),
            "qr_data_url": qr_data_url,
            "razorpay_checkout": {
                "enabled": bool(order_info.get("order_id") and order_info.get("key_id")),
                "key_id": order_info.get("key_id"),
                "order_id": order_info.get("order_id"),
                "amount_paise": amount_paise,
                "currency": "INR",
                "name": user["full_name"],
                "description": note or f"Receive {tx_id}",
            },
        }
    )


@payment_bp.route("/receive/verify", methods=["POST"])
@login_required
def verify_receive_payment():
    """Verify Razorpay Sandbox Checkout signature and mark received payment status."""
    data = request.get_json(silent=True) or {}
    tx_id = str(data.get("tx_id") or "").strip()
    order_id = str(data.get("razorpay_order_id") or "").strip()
    payment_id = str(data.get("razorpay_payment_id") or "").strip()
    signature = str(data.get("razorpay_signature") or "").strip()

    if not all([tx_id, order_id, payment_id, signature]):
        return jsonify({"error": "Missing Razorpay payment verification fields."}), 400

    db = get_db()
    tx = db.execute(
        "SELECT * FROM transactions WHERE tx_id = ? AND user_id = ? AND direction = 'RECEIVED'",
        (tx_id, g.current_user["id"]),
    ).fetchone()
    if tx is None:
        return jsonify({"error": "Receive transaction not found."}), 404
    if tx["provider_order_id"] != order_id:
        return jsonify({"error": "Razorpay order ID mismatch."}), 400

    gateway = PaymentGateway(current_app.config)
    try:
        verified = gateway.verify_receive_payment(order_id, payment_id, signature)
    except PaymentProviderError as exc:
        return jsonify({"error": str(exc)}), 400

    if verified["amount_paise"] != int(tx["amount_paise"]):
        return jsonify({"error": "Verified payment amount mismatch."}), 400

    now = utc_now_iso()
    db.execute(
        """
        UPDATE transactions
        SET status = ?,
            provider_payment_id = ?,
            counterparty_name = ?,
            counterparty_vpa = ?,
            status_reason = ?,
            confirmed_via = 'PROVIDER_VERIFY',
            updated_at = ?
        WHERE tx_id = ?
        """,
        (
            verified["status"],
            verified["provider_payment_id"],
            verified["sender_name"],
            verified["sender_vpa"],
            f"Verified via Razorpay ({verified['method']} - {verified['provider_status']})",
            now,
            tx_id,
        ),
    )
    amt_fmt = format_inr_from_paise(int(tx["amount_paise"]))
    _create_notification(
        db,
        g.current_user["id"],
        tx_id,
        f"Payment Received: {verified['status']}",
        f"₹{amt_fmt} from {verified['sender_name']} ({verified['provider_payment_id']})",
        level="success" if verified["status"] == "SUCCESS" else "warning",
    )
    db.commit()

    updated = db.execute("SELECT * FROM transactions WHERE tx_id = ?", (tx_id,)).fetchone()
    return jsonify({"verified": True, "transaction": _serialize_transaction(updated)})


@payment_bp.route("/webhook/razorpay", methods=["POST"])
def razorpay_webhook():
    """Authenticated Razorpay Webhook handler (verified via HMAC X-Razorpay-Signature)."""
    raw_body = request.get_data(as_text=True)
    signature = request.headers.get("X-Razorpay-Signature", "")
    gateway = PaymentGateway(current_app.config)

    if not gateway.verify_webhook_signature(raw_body, signature):
        return jsonify({"error": "Invalid webhook signature."}), 401

    try:
        event = json.loads(raw_body)
    except json.JSONDecodeError:
        return jsonify({"error": "Invalid JSON payload."}), 400

    event_name = str(event.get("event") or "")
    payload = event.get("payload") or {}
    db = get_db()
    now = utc_now_iso()

    if event_name in {"payment.captured", "payment.failed"}:
        entity = (payload.get("payment") or {}).get("entity") or {}
        order_id = entity.get("order_id")
        payment_id = entity.get("id")
        if order_id:
            tx = db.execute(
                "SELECT * FROM transactions WHERE provider_order_id = ?", (order_id,)
            ).fetchone()
            if tx:
                # Never regress or duplicate notifications for an already-terminal transaction
                if tx["status"] in {"SUCCESS", "BLOCKED"}:
                    return jsonify({"received": True, "ignored": "terminal_status"})

                if event_name == "payment.captured":
                    paid_amount = entity.get("amount")
                    if paid_amount is not None and int(paid_amount) != int(tx["amount_paise"]):
                        return jsonify({"error": "Webhook payment amount mismatch."}), 400

                new_status = "SUCCESS" if event_name == "payment.captured" else "FAILED"
                sender_vpa = entity.get("vpa") or tx["counterparty_vpa"] or ""
                sender_name = sender_vpa or entity.get("email") or tx["counterparty_name"]
                reason = (
                    f"Webhook {event_name} ({entity.get('method', 'upi')})"
                    if new_status == "SUCCESS"
                    else f"Webhook {event_name}: {entity.get('error_description', 'Payment failed')}"
                )
                db.execute(
                    """
                    UPDATE transactions
                    SET status = ?, provider_payment_id = ?, counterparty_name = ?,
                        counterparty_vpa = ?, status_reason = ?, confirmed_via = 'PROVIDER_WEBHOOK',
                        updated_at = ?
                    WHERE tx_id = ?
                    """,
                    (new_status, payment_id, sender_name, sender_vpa, reason, now, tx["tx_id"]),
                )
                _create_notification(
                    db,
                    tx["user_id"],
                    tx["tx_id"],
                    f"UPI Payment {new_status}",
                    f"₹{format_inr_from_paise(int(tx['amount_paise']))} from {sender_name}",
                    level="success" if new_status == "SUCCESS" else "error",
                )
                db.commit()

    elif event_name in {"payout.processed", "payout.failed", "payout.reversed"}:
        entity = (payload.get("payout") or {}).get("entity") or {}
        payout_id = entity.get("id")
        if payout_id:
            tx = db.execute(
                "SELECT * FROM transactions WHERE provider_payout_id = ?", (payout_id,)
            ).fetchone()
            if tx:
                if tx["status"] in {"SUCCESS", "BLOCKED"} and event_name != "payout.reversed":
                    return jsonify({"received": True, "ignored": "terminal_status"})

                new_status = "SUCCESS" if event_name == "payout.processed" else "FAILED"
                db.execute(
                    """
                    UPDATE transactions
                    SET status = ?, status_reason = ?, confirmed_via = 'PROVIDER_WEBHOOK', updated_at = ?
                    WHERE tx_id = ?
                    """,
                    (new_status, f"Webhook {event_name}", now, tx["tx_id"]),
                )
                _create_notification(
                    db,
                    tx["user_id"],
                    tx["tx_id"],
                    f"UPI Payout {new_status}",
                    f"₹{format_inr_from_paise(int(tx['amount_paise']))} to {tx['counterparty_vpa']}",
                    level="success" if new_status == "SUCCESS" else "error",
                )
                db.commit()

    return jsonify({"received": True})
