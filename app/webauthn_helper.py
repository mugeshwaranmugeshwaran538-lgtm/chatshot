"""WebAuthn (Passkey / Windows Hello / Biometric) registration and verification helpers."""

from __future__ import annotations

import json
from typing import Any


def _load_webauthn():
    """Import webauthn lazily so the app still starts if native cbor2 DLL is blocked by OS policy."""
    try:
        import webauthn
        from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
        from webauthn.helpers.structs import (
            AuthenticatorSelectionCriteria,
            PublicKeyCredentialDescriptor,
            ResidentKeyRequirement,
            UserVerificationRequirement,
        )
    except (ImportError, OSError) as exc:
        raise RuntimeError(
            "WebAuthn biometric passkeys are unavailable in this environment "
            f"(dependency failed to load: {exc}). Use Password or App Lock PIN instead."
        ) from exc
    return (
        webauthn,
        base64url_to_bytes,
        bytes_to_base64url,
        AuthenticatorSelectionCriteria,
        PublicKeyCredentialDescriptor,
        ResidentKeyRequirement,
        UserVerificationRequirement,
    )


def resolve_rp_and_origins(config: dict[str, Any], request_host: str, request_origin: str | None) -> tuple[str, list[str]]:
    """Determine RP ID and strictly configured allowed origins for WebAuthn."""
    hostname = (request_host or "").split(":")[0].lower()
    rp_id = config.get("WEBAUTHN_RP_ID") or "localhost"
    if hostname in {"localhost", "127.0.0.1"}:
        rp_id = "localhost"

    origins: list[str] = []
    cfg_origin = (config.get("WEBAUTHN_ORIGIN") or "").strip()
    if cfg_origin:
        origins.append(cfg_origin)
    for local_origin in ("http://localhost:5000", "http://127.0.0.1:5000"):
        if local_origin not in origins:
            origins.append(local_origin)
    # Only include the configured port variant if running locally on a custom port
    if ":" in (request_host or "") and hostname in {"localhost", "127.0.0.1"}:
        port = request_host.split(":", 1)[1]
        if port.isdigit():
            for host_variant in ("localhost", "127.0.0.1"):
                candidate = f"http://{host_variant}:{port}"
                if candidate not in origins:
                    origins.append(candidate)
    return rp_id, origins


def create_registration_options(
    rp_id: str,
    rp_name: str,
    user_id: int,
    username: str,
    full_name: str,
    existing_credential_ids: list[str],
) -> tuple[dict[str, Any], str]:
    """Generate WebAuthn registration options and return (options_dict, challenge_b64url)."""
    (
        webauthn,
        base64url_to_bytes,
        bytes_to_base64url,
        AuthenticatorSelectionCriteria,
        PublicKeyCredentialDescriptor,
        ResidentKeyRequirement,
        UserVerificationRequirement,
    ) = _load_webauthn()
    exclude = [
        PublicKeyCredentialDescriptor(id=base64url_to_bytes(cid))
        for cid in existing_credential_ids
    ]
    options = webauthn.generate_registration_options(
        rp_id=rp_id,
        rp_name=rp_name,
        user_id=str(user_id).encode("utf-8"),
        user_name=username,
        user_display_name=full_name,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
        exclude_credentials=exclude,
    )
    options_json = json.loads(webauthn.options_to_json(options))
    return options_json, bytes_to_base64url(options.challenge)


def verify_registration(
    credential_payload: dict[str, Any],
    expected_challenge_b64url: str,
    rp_id: str,
    expected_origins: list[str],
) -> dict[str, Any]:
    """Verify WebAuthn registration attestation and return credential bytes encoded as base64url."""
    webauthn, base64url_to_bytes, bytes_to_base64url, *_ = _load_webauthn()
    verification = webauthn.verify_registration_response(
        credential=credential_payload,
        expected_challenge=base64url_to_bytes(expected_challenge_b64url),
        expected_rp_id=rp_id,
        expected_origin=expected_origins,
        require_user_verification=False,
    )
    return {
        "credential_id": bytes_to_base64url(verification.credential_id),
        "public_key": bytes_to_base64url(verification.credential_public_key),
        "sign_count": int(verification.sign_count),
    }


def create_authentication_options(
    rp_id: str,
    credential_ids: list[str],
) -> tuple[dict[str, Any], str]:
    """Generate WebAuthn assertion options and return (options_dict, challenge_b64url)."""
    (
        webauthn,
        base64url_to_bytes,
        bytes_to_base64url,
        _,
        PublicKeyCredentialDescriptor,
        _,
        UserVerificationRequirement,
    ) = _load_webauthn()
    allow = [
        PublicKeyCredentialDescriptor(id=base64url_to_bytes(cid))
        for cid in credential_ids
    ]
    options = webauthn.generate_authentication_options(
        rp_id=rp_id,
        allow_credentials=allow,
        user_verification=UserVerificationRequirement.PREFERRED,
    )
    options_json = json.loads(webauthn.options_to_json(options))
    return options_json, bytes_to_base64url(options.challenge)


def verify_authentication(
    credential_payload: dict[str, Any],
    expected_challenge_b64url: str,
    rp_id: str,
    expected_origins: list[str],
    stored_public_key_b64url: str,
    current_sign_count: int,
) -> int:
    """Verify WebAuthn assertion and return updated sign count."""
    webauthn, base64url_to_bytes, *_ = _load_webauthn()
    verification = webauthn.verify_authentication_response(
        credential=credential_payload,
        expected_challenge=base64url_to_bytes(expected_challenge_b64url),
        expected_rp_id=rp_id,
        expected_origin=expected_origins,
        credential_public_key=base64url_to_bytes(stored_public_key_b64url),
        credential_current_sign_count=current_sign_count,
        require_user_verification=False,
    )
    return int(verification.new_sign_count)
