"""Notification routes for payment alerts and security events."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from app.db import get_db
from app.security import login_required

notification_bp = Blueprint("notifications", __name__, url_prefix="/api/notifications")


@notification_bp.route("", methods=["GET"])
@login_required
def list_notifications():
    db = get_db()
    rows = db.execute(
        """
        SELECT id, tx_id, title, message, level, is_read, created_at
        FROM notifications
        WHERE user_id = ?
        ORDER BY created_at DESC, id DESC
        LIMIT 50
        """,
        (g.current_user["id"],),
    ).fetchall()

    items = [
        {
            "id": r["id"],
            "tx_id": r["tx_id"],
            "title": r["title"],
            "message": r["message"],
            "level": r["level"],
            "is_read": bool(r["is_read"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]
    unread_count = sum(1 for item in items if not item["is_read"])
    return jsonify({"notifications": items, "unread_count": unread_count})


@notification_bp.route("/read", methods=["POST"])
@login_required
def mark_read():
    data = request.get_json(silent=True) or {}
    notif_id = data.get("id")
    db = get_db()
    if notif_id is not None:
        db.execute(
            "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
            (int(notif_id), g.current_user["id"]),
        )
    else:
        db.execute(
            "UPDATE notifications SET is_read = 1 WHERE user_id = ?",
            (g.current_user["id"],),
        )
    db.commit()
    return jsonify({"ok": True})
