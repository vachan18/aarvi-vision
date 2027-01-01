"""Biometric Consent Audit Trail & Timestamping ([E4] Issue #56).

Manages cryptographic consent verification records, policy hashes,
and exportable compliance certificates for facial biometric processing.
"""
from datetime import datetime, timezone
import hashlib
import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

CANONICAL_CONSENT_POLICY_V1 = (
    "I hereby give explicit, informed, and voluntary consent for this application to capture, process, "
    "and extract mathematical 128-dimensional facial embeddings for the sole purpose of real-time "
    "assistive person and expression recognition. All biometric representations remain stored 100% "
    "locally on this device and are never transmitted to third parties or external cloud servers."
)

CONSENT_POLICY_HASH_V1 = hashlib.sha256(CANONICAL_CONSENT_POLICY_V1.encode("utf-8")).hexdigest()

# Used while an outside copy is kept (SNAPSHOT_DATABASE_URL): v1 promises that nothing leaves this device.
CANONICAL_CONSENT_POLICY_V2 = (
    "I hereby give explicit, informed, and voluntary consent for this application to capture, process, "
    "and extract mathematical 128-dimensional facial embeddings for the sole purpose of real-time "
    "assistive person and expression recognition. Recognition runs only on the server running this "
    "application. An encrypted copy of my name, photos, face data and recognition history is kept with an "
    "external database provider, which does not receive the key needed to read it. It is removed from that "
    "copy when I am removed here."
)

CONSENT_POLICY_HASH_V2 = hashlib.sha256(CANONICAL_CONSENT_POLICY_V2.encode("utf-8")).hexdigest()

# hash -> (version, text, storage guarantee)
_POLICIES = {
    CONSENT_POLICY_HASH_V1: (
        "v1.0", CANONICAL_CONSENT_POLICY_V1, "100% on-device local storage. No external biometric telemetry."
    ),
    CONSENT_POLICY_HASH_V2: (
        "v2.0", CANONICAL_CONSENT_POLICY_V2,
        "Stored on this server, with an encrypted copy at an external database provider that cannot read it.",
    ),
}


class ConsentService:
    POLICY_HASH_OFFSITE = CONSENT_POLICY_HASH_V2
    POLICY_TEXT = CANONICAL_CONSENT_POLICY_V1
    POLICY_HASH = CONSENT_POLICY_HASH_V1
    POLICY_VERSION = "v1.0"

    @classmethod
    def hash_client_ip(cls, ip: Optional[str]) -> str:
        """Create privacy-preserving pseudonymized client IP hash."""
        clean_ip = (ip or "127.0.0.1").strip()
        from flask import current_app
        salt = current_app.config.get("SECRET_KEY", "ai-person:ip-salt:")
        return hashlib.sha256(f"{salt}:{clean_ip}".encode("utf-8")).hexdigest()[:16]

    @classmethod
    def build_consent_record(cls, client_ip: Optional[str] = None) -> Dict[str, str]:
        """Generate audit trail fields for a new person registration."""
        from flask import current_app
        policy_hash = (
            CONSENT_POLICY_HASH_V2 if current_app.config.get("SNAPSHOT_DATABASE_URL") else CONSENT_POLICY_HASH_V1
        )
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return {
            "consent_given_at": now_iso,
            "consent_version": _POLICIES[policy_hash][0],
            "consent_policy_hash": policy_hash,
            "client_ip_hash": cls.hash_client_ip(client_ip),
        }

    @classmethod
    def generate_certificate(cls, person: Dict[str, Any]) -> Dict[str, Any]:
        """Generate a structured, verifiable biometric consent certificate."""
        given_at = person.get("consent_given_at") or person.get("created_at")
        policy_hash = person.get("consent_policy_hash") or cls.POLICY_HASH
        is_verified = policy_hash in _POLICIES
        _version, policy_text, guarantee = _POLICIES.get(policy_hash, _POLICIES[cls.POLICY_HASH])

        return {
            "certificate_id": f"CERT-BIO-{person['id']}-{given_at[:10].replace('-', '')}",
            "person_id": person["id"],
            "person_name": person["name"],
            "consent_status": "GRANTED",
            "consent_version": person.get("consent_version", cls.POLICY_VERSION),
            "consent_timestamp_utc": given_at,
            "policy_text": policy_text,
            "policy_sha256_hash": policy_hash,
            "pseudonymized_client_hash": person.get("client_ip_hash", "local"),
            "storage_guarantee": guarantee,
            "verified": is_verified,
        }

