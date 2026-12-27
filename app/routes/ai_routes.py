"""AI Chat and Voice Assistant routes (Tamil & English)."""

from __future__ import annotations

import json

from flask import Blueprint, g, jsonify, request

from app.ai_assistant import process_ai_message
from app.db import get_db
from app.rate_limit import rate_limit
from app.security import login_required, reject_upi_pin_fields, utc_now_iso, ValidationError

ai_bp = Blueprint("ai", __name__, url_prefix="/api/ai")


@ai_bp.route("/history", methods=["GET"])
@login_required
def get_ai_history():
    db = get_db()
    rows = db.execute(
        """
        SELECT id, role, language, content, intent_json, created_at
        FROM ai_messages
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 30
        """,
        (g.current_user["id"],),
    ).fetchall()
    messages = [
        {
            "id": r["id"],
            "role": r["role"],
            "language": r["language"],
            "content": r["content"],
            "intent": json.loads(r["intent_json"]) if r["intent_json"] else None,
            "created_at": r["created_at"],
        }
        for r in reversed(rows)
    ]
    return jsonify({"messages": messages})


@ai_bp.route("/chat", methods=["POST"])
@rate_limit("ai_chat", max_requests=25, window_seconds=60)
@login_required
def ai_chat():
    data = request.get_json(silent=True) or {}
    try:
        reject_upi_pin_fields(data)
    except ValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    message = str(data.get("message") or "").strip()
    if not message:
        return jsonify({"error": "Message cannot be empty."}), 400
    if len(message) > 1000:
        return jsonify({"error": "Message is too long (max 1000 characters)."}), 400

    language_hint = data.get("language") or g.current_user["preferred_language"]
    db = get_db()
    result = process_ai_message(
        message=message,
        db=db,
        user_row=g.current_user,
        language_hint=language_hint,
    )

    now = utc_now_iso()
    db.execute(
        """
        INSERT INTO ai_messages (user_id, role, language, content, intent_json, created_at)
        VALUES (?, 'user', ?, ?, NULL, ?)
        """,
        (g.current_user["id"], result["language"], message, now),
    )
    intent_meta = {
        "action": result["action"],
        "target": result["target"],
        "amount_inr": result["amount_inr"],
        "recipient_vpa": result["recipient_vpa"],
        "recipient_name": result["recipient_name"],
        "note": result["note"],
    }
    db.execute(
        """
        INSERT INTO ai_messages (user_id, role, language, content, intent_json, created_at)
        VALUES (?, 'assistant', ?, ?, ?, ?)
        """,
        (
            g.current_user["id"],
            result["language"],
            result["reply"],
            json.dumps(intent_meta, ensure_ascii=False),
            now,
        ),
    )
    db.commit()

    return jsonify(result)
