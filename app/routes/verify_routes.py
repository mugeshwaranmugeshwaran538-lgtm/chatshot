"""Aadhaar (demo format + Verhoeff checksum only — never stored) and IFSC lookup routes."""

from __future__ import annotations

import re

import requests
from flask import Blueprint, jsonify, request

from app.rate_limit import rate_limit
from app.security import ValidationError, login_required, reject_upi_pin_fields

verify_bp = Blueprint("verify", __name__, url_prefix="/api/verify")

AADHAAR_RE = re.compile(r"^[2-9]\d{11}$")
IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")

# Verhoeff dihedral group D5 multiplication table
_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)

# Verhoeff permutation table
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)


def _verhoeff_valid(number_str: str) -> bool:
    """Return True if a numeric string passes the Verhoeff checksum."""
    checksum = 0
    for idx, ch in enumerate(reversed(number_str)):
        checksum = _VERHOEFF_D[checksum][_VERHOEFF_P[idx % 8][int(ch)]]
    return checksum == 0


@verify_bp.route("/aadhaar", methods=["POST"])
@rate_limit("verify_aadhaar", max_requests=15, window_seconds=60)
@login_required
def verify_aadhaar_demo():
    """Validate 12-digit Aadhaar format + Verhoeff checksum WITHOUT storing or logging it."""
    data = request.get_json(silent=True) or {}
    try:
        reject_upi_pin_fields(data)
    except ValidationError as exc:
        return jsonify({"valid": False, "error": str(exc)}), 400

    raw = str(data.get("aadhaar_number") or "")
    digits = re.sub(r"[\s-]", "", raw)

    if not AADHAAR_RE.match(digits):
        return (
            jsonify(
                {
                    "valid": False,
                    "error": "Invalid Aadhaar format. Must be 12 digits and start with 2–9.",
                    "demo_only": True,
                }
            ),
            400,
        )

    if not _verhoeff_valid(digits):
        return (
            jsonify(
                {
                    "valid": False,
                    "error": "Invalid Aadhaar number (Verhoeff checksum failed).",
                    "demo_only": True,
                }
            ),
            400,
        )

    masked = f"XXXX-XXXX-{digits[-4:]}"
    return jsonify(
        {
            "valid": True,
            "masked_aadhaar": masked,
            "demo_only": True,
            "stored": False,
            "message": (
                f"Demo format check passed for {masked}. "
                "No real UIDAI KYC was performed and no Aadhaar number is stored."
            ),
        }
    )


@verify_bp.route("/ifsc", methods=["POST"])
@rate_limit("verify_ifsc", max_requests=20, window_seconds=60)
@login_required
def verify_ifsc():
    """Validate RBI IFSC format and look up branch details via Razorpay's public IFSC API."""
    data = request.get_json(silent=True) or {}
    try:
        reject_upi_pin_fields(data)
    except ValidationError as exc:
        return jsonify({"valid": False, "error": str(exc)}), 400

    code = str(data.get("ifsc_code") or "").strip().upper()
    if not IFSC_RE.match(code):
        return (
            jsonify(
                {
                    "valid": False,
                    "error": "Invalid IFSC format. Expected 11 characters like SBIN0000300.",
                }
            ),
            400,
        )

    try:
        resp = requests.get(f"https://ifsc.razorpay.com/{code}", timeout=6)
        if resp.status_code == 404:
            return (
                jsonify(
                    {
                        "valid": False,
                        "ifsc": code,
                        "error": f"IFSC code '{code}' was not found.",
                    }
                ),
                404,
            )
        if resp.ok:
            info = resp.json()
            return jsonify(
                {
                    "valid": True,
                    "lookup_ok": True,
                    "ifsc": info.get("IFSC") or code,
                    "bank": info.get("BANK") or "",
                    "branch": info.get("BRANCH") or "",
                    "city": info.get("CITY") or "",
                    "district": info.get("DISTRICT") or "",
                    "state": info.get("STATE") or "",
                }
            )
    except requests.RequestException:
        pass

    return jsonify(
        {
            "valid": True,
            "lookup_ok": False,
            "ifsc": code,
            "bank": "",
            "branch": "",
            "message": "IFSC format is valid (live bank lookup unavailable offline).",
        }
    )
