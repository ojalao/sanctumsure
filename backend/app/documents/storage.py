"""Original-file storage. Files are encrypted at rest and only reachable through
signed, short-lived URLs issued to users who can see the document."""
import base64
import hashlib
import hmac
import os
import time
import uuid
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings


def _key() -> bytes:
    return hashlib.sha256(get_settings().storage_encryption_key.encode()).digest()


class LocalEncryptedStorage:
    """Development / single-node storage: AES-256-GCM per object, random nonce."""

    def __init__(self, root: str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def put(self, org_id: uuid.UUID, data: bytes) -> str:
        key = f"{org_id}/{uuid.uuid4().hex}"
        nonce = os.urandom(12)
        blob = nonce + AESGCM(_key()).encrypt(nonce, data, key.encode())
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
        return key

    def get(self, key: str) -> bytes:
        blob = (self.root / key).read_bytes()
        return AESGCM(_key()).decrypt(blob[:12], blob[12:], key.encode())

    def delete(self, key: str) -> None:
        (self.root / key).unlink(missing_ok=True)


class S3Storage:
    """S3-compatible storage with SSE-KMS. Requires bucket versioning and a lifecycle
    policy configured in infrastructure. Not exercised by the automated tests."""

    def __init__(self, bucket: str, kms_key_id: str | None):
        import boto3
        self.s3 = boto3.client("s3")
        self.bucket, self.kms = bucket, kms_key_id

    def put(self, org_id: uuid.UUID, data: bytes) -> str:
        key = f"{org_id}/{uuid.uuid4().hex}"
        extra = {"ServerSideEncryption": "aws:kms"} | ({"SSEKMSKeyId": self.kms} if self.kms else {})
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=data, **extra)
        return key

    def get(self, key: str) -> bytes:
        return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def delete(self, key: str) -> None:
        self.s3.delete_object(Bucket=self.bucket, Key=key)


_storage = None


def storage():
    global _storage
    if _storage is None:
        s = get_settings()
        _storage = S3Storage(s.s3_bucket, s.s3_kms_key_id) if s.storage_backend == "s3" else LocalEncryptedStorage(s.storage_dir)
    return _storage


# ---- Signed, time-limited download links ----

def sign_download(version_id: uuid.UUID, user_id: uuid.UUID, disposition: str = "attachment") -> str:
    exp = int(time.time()) + get_settings().file_url_seconds
    payload = f"{version_id}.{user_id}.{exp}.{disposition}"
    sig = hmac.new(_key(), payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=") + "." + base64.urlsafe_b64encode(sig).decode().rstrip("=")


def verify_download(token: str) -> tuple[uuid.UUID, uuid.UUID, str] | None:
    try:
        p, s = token.split(".")
        payload = base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)).decode()
        sig = base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
        if not hmac.compare_digest(sig, hmac.new(_key(), payload.encode(), hashlib.sha256).digest()):
            return None
        vid, uid, exp, disp = payload.split(".")
        if int(exp) < time.time():
            return None
        return uuid.UUID(vid), uuid.UUID(uid), disp
    except Exception:  # noqa: BLE001 - any malformed token is simply invalid
        return None
