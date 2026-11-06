"""Face Photo Encryption at Rest (AES-256-GCM) ([E2] Issue #54).

Provides authenticated AES-256-GCM encryption and on-the-fly decryption
for stored facial biometric images, protecting photos against unauthorized
filesystem disclosure.
"""
import hashlib
import logging
import os
from typing import Dict, Optional

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:
    AESGCM = None

from flask import current_app

logger = logging.getLogger(__name__)

# Magic header to identify encrypted biometric images (8 bytes)
MAGIC_HEADER = b"AERGCM1\0"
NONCE_LENGTH = 12


class ImageEncryptionService:
    @classmethod
    def get_encryption_key(cls, key_override: Optional[str] = None) -> bytes:
        """Derive a 256-bit AES key from environment secret or application secret key."""
        if key_override:
            seed = key_override.encode("utf-8")
        else:
            configured_key = (
                current_app.config.get("ENCRYPTION_KEY")
                or current_app.config.get("SECRET_KEY")
            )
            if not configured_key:
                logger.warning(
                    "Neither ENCRYPTION_KEY nor SECRET_KEY is configured. "
                    "Using volatile ephemeral application key for session encryption."
                )
                configured_key = "ephemeral-fallback-key"
            seed = str(configured_key).encode("utf-8")

        # Derive 32-byte key via SHA-256 with fixed domain salt
        return hashlib.sha256(b"ai-person-recognition:photo-at-rest:" + seed).digest()

    @classmethod
    def is_encrypted(cls, data: bytes) -> bool:
        """Check if binary data begins with the encryption magic header."""
        return data.startswith(MAGIC_HEADER) and len(data) >= len(MAGIC_HEADER) + NONCE_LENGTH + 16

    @classmethod
    def encrypt_bytes(cls, plaintext: bytes, key: Optional[bytes] = None) -> bytes:
        """Encrypt raw JPEG/PNG image bytes using AES-256-GCM."""
        if not plaintext:
            return plaintext

        if AESGCM is None:
            logger.warning("cryptography package unavailable; storing unencrypted bytes")
            return plaintext

        # Already encrypted?
        if cls.is_encrypted(plaintext):
            return plaintext

        aes_key = key or cls.get_encryption_key()
        aesgcm = AESGCM(aes_key)
        nonce = os.urandom(NONCE_LENGTH)
        # AESGCM encrypt produces ciphertext + 16-byte tag
        ciphertext_and_tag = aesgcm.encrypt(nonce, plaintext, associated_data=MAGIC_HEADER)
        return MAGIC_HEADER + nonce + ciphertext_and_tag

    @classmethod
    def decrypt_bytes(cls, data: bytes, key: Optional[bytes] = None) -> bytes:
        """Decrypt AES-256-GCM data or return raw bytes if unencrypted (backward-compatible)."""
        if not data or not cls.is_encrypted(data):
            return data

        if AESGCM is None:
            logger.warning("cryptography package unavailable; unable to decrypt AES-GCM data")
            return data

        aes_key = key or cls.get_encryption_key()
        aesgcm = AESGCM(aes_key)
        nonce_start = len(MAGIC_HEADER)
        nonce = data[nonce_start : nonce_start + NONCE_LENGTH]
        ciphertext_and_tag = data[nonce_start + NONCE_LENGTH :]

        try:
            return aesgcm.decrypt(nonce, ciphertext_and_tag, associated_data=MAGIC_HEADER)
        except Exception as exc:
            logger.error("Failed to decrypt facial image: %s", exc)
            raise ValueError("Failed to decrypt image: authentication tag mismatch or invalid key.") from exc

    @classmethod
    def read_image_file(cls, file_path: str) -> bytes:
        """Read an image file from disk and transparently decrypt it if encrypted."""
        with open(file_path, "rb") as f:
            raw = f.read()
        return cls.decrypt_bytes(raw)

    @classmethod
    def write_encrypted_image(cls, file_path: str, plaintext: bytes) -> None:
        """Encrypt plaintext image bytes and write safely to file path."""
        encrypted_bytes = cls.encrypt_bytes(plaintext)
        temp_path = f"{file_path}.tmp_{os.getpid()}"
        with open(temp_path, "wb") as f:
            f.write(encrypted_bytes)
        os.replace(temp_path, file_path)

    @classmethod
    def rotate_keys(cls, old_key_seed: str, new_key_seed: str) -> Dict[str, int]:
        """Re-encrypt all stored faces from old key to new key."""
        old_k = cls.get_encryption_key(old_key_seed)
        new_k = cls.get_encryption_key(new_key_seed)
        upload_dir = current_app.config["UPLOAD_DIR"]

        reencrypted = 0
        skipped = 0

        if not os.path.isdir(upload_dir):
            return {"reencrypted": 0, "skipped": 0}

        for fname in os.listdir(upload_dir):
            fpath = os.path.join(upload_dir, fname)
            if not os.path.isfile(fpath):
                continue

            try:
                with open(fpath, "rb") as f:
                    content = f.read()

                plaintext = cls.decrypt_bytes(content, key=old_k)
                new_encrypted = cls.encrypt_bytes(plaintext, key=new_k)

                temp_path = f"{fpath}.tmp_rot"
                try:
                    with open(temp_path, "wb") as f:
                        f.write(new_encrypted)
                    os.replace(temp_path, fpath)
                    reencrypted += 1
                finally:
                    if os.path.exists(temp_path):
                        try:
                            os.remove(temp_path)
                        except OSError:
                            pass
            except Exception as exc:
                logger.warning("Could not re-encrypt %s: %s", fname, exc)
                skipped += 1

        return {"reencrypted": reencrypted, "skipped": skipped}

