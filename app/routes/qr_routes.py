"""UPI QR generation and validation routes (never auto-executes payments)."""

from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify, request

from app.security import (
    TransactionLimitError,
    ValidationError,
    login_required,
    parse_and_validate_amount,
)
from app.upi_utils import (
    build_upi_uri,
    generate_qr_data_url,
    parse_upi_qr,
    validate_upi_vpa,
)

qr_bp = Blueprint("qr", __name__, url_prefix="/api/qr")


@qr_bp.route("/my", methods=["GET"])
@login_required
def get_my_qr():
    user = g.current_user
    vpa = (user["upi_vpa"] or "").strip() or current_app.config.get("DEFAULT_UPI_VPA", "")
    if not vpa:
        return (
            jsonify(
                {
                    "configured": False,
                    "error": "Please set your UPI ID (e.g., yourname@bank) in Profile to generate your personal UPI QR code.",
                }
            ),
            200,
        )

    try:
        valid_vpa = validate_upi_vpa(vpa)
    except ValidationError as exc:
        return jsonify({"configured": False, "error": str(exc)}), 400

    raw_amount = request.args.get("amount", "").strip()
    note = request.args.get("note", "").strip()
    amount_inr = None
    if raw_amount:
        try:
            dec_am, _ = parse_and_validate_amount(raw_amount)
            amount_inr = f"{dec_am:.2f}"
        except (TransactionLimitError, ValidationError) as exc:
            return jsonify({"error": str(exc)}), 400

    display_name = user["full_name"] or current_app.config.get(
        "DEFAULT_DISPLAY_NAME", "ChatShot"
    )
    upi_uri = build_upi_uri(
        vpa=valid_vpa,
        name=display_name,
        amount_inr=amount_inr,
        note=note or None,
    )
    qr_data_url = generate_qr_data_url(upi_uri)
    return jsonify(
        {
            "configured": True,
            "upi_vpa": valid_vpa,
            "display_name": display_name,
            "amount_inr": amount_inr,
            "note": note,
            "upi_uri": upi_uri,
            "qr_data_url": qr_data_url,
        }
    )


@qr_bp.route("/app-link", methods=["GET"])
@login_required
def get_app_link_qr():
    """Return a scannable QR code for opening this ChatShot web app on a phone or tablet."""
    base_url = request.url_root.rstrip("/")
    # Render/Vercel terminate TLS at the proxy; prefer https for non-localhost hosts
    if base_url.startswith("http://") and not any(
        h in base_url for h in ("localhost", "127.0.0.1")
    ):
        base_url = "https://" + base_url[len("http://"):]
    return jsonify(
        {
            "url": base_url,
            "qr_data_url": generate_qr_data_url(base_url),
        }
    )


@qr_bp.route("/parse", methods=["POST"])
@login_required
def parse_scanned_qr():
    """Validate a scanned UPI QR payload without initiating any transaction."""
    data = request.get_json(silent=True) or {}
    payload = data.get("payload", "")
    try:
        parsed = parse_upi_qr(payload)
        parsed["auto_executed"] = False
        return jsonify(parsed)
    except ValidationError as exc:
        return jsonify({"valid": False, "error": str(exc), "auto_executed": False}), 400
