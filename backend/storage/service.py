"""
MinIO/S3-compatible object storage service wrapper.
Uses boto3 with the S3 API — works identically against AWS S3 if endpoint is changed.
"""
import io
import logging
import os
import re
import socket
import uuid
from urllib.parse import urlsplit
import boto3
from botocore.client import Config as BotoConfig
from config import config
from storage.extractor import extract_text_from_document

logger = logging.getLogger(__name__)


def _resolve_minio_endpoint(raw_endpoint: str) -> tuple[str, bool]:
    """Return (endpoint_url, is_local_or_lan) preferring IPv4 for Windows localhost."""
    protocol = "https" if config.MINIO_USE_SSL else "http"
    ep = (raw_endpoint or "").strip()
    if not ep.startswith(("http://", "https://")):
        ep = f"{protocol}://{ep}"
    parsed = urlsplit(ep)
    host = (parsed.hostname or "").lower()
    is_local = host in ("localhost", "127.0.0.1", "::1", "minio") or host.startswith(("10.", "192.168.", "172."))
    if os.name == "nt" and host == "localhost":
        try:
            ipv4 = socket.getaddrinfo("localhost", parsed.port or 9000, socket.AF_INET)[0][4][0]
            ep = ep.replace("://localhost", f"://{ipv4}", 1)
        except Exception:
            pass
    return ep, is_local


def _get_client():
    endpoint, is_local = _resolve_minio_endpoint(config.MINIO_ENDPOINT)
    cfg_kwargs = {
        "signature_version": "s3v4",
        "connect_timeout": 3,
        "read_timeout": 10,
        "retries": {"max_attempts": 1},
        "s3": {"addressing_style": "path"},
    }
    if is_local:
        cfg_kwargs["proxies"] = {}
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=config.MINIO_ACCESS_KEY,
        aws_secret_access_key=config.MINIO_SECRET_KEY,
        config=BotoConfig(**cfg_kwargs),
        region_name="us-east-1",  # MinIO doesn't enforce region; required by boto3
    )


def check_storage_connection() -> bool:
    """Health check — returns True if MinIO is reachable."""
    try:
        client = _get_client()
        client.list_buckets()
        return True
    except Exception:
        return False


def ensure_bucket_exists(bucket: str) -> None:
    """Verify or auto-create an S3 bucket in MinIO."""
    try:
        client = _get_client()
        try:
            client.head_bucket(Bucket=bucket)
        except Exception:
            client.create_bucket(Bucket=bucket)
            logger.info("Created S3 bucket '%s'", bucket)
    except Exception as exc:
        logger.warning("Could not verify/create bucket '%s': %s", bucket, str(exc))


def upload_file(bucket: str, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
    """Upload bytes to MinIO. Returns the object key."""
    client = _get_client()
    client.put_object(Bucket=bucket, Key=key, Body=data, ContentType=content_type)
    return key


def download_file(bucket: str, key: str) -> bytes:
    """Download object from MinIO. Returns raw bytes."""
    client = _get_client()
    response = client.get_object(Bucket=bucket, Key=key)
    return response["Body"].read()


def delete_file(bucket: str, key: str) -> None:
    """Delete object from MinIO."""
    client = _get_client()
    client.delete_object(Bucket=bucket, Key=key)


def upload_document(
    user_id: str,
    conversation_id: str,
    filename: str,
    data: bytes,
    content_type: str = "application/octet-stream"
) -> tuple[str, str]:
    """
    Extracts text from document, uploads bytes to MinIO S3 bucket,
    and returns tuple of (s3_key, extracted_text).
    """
    bucket = config.MINIO_BUCKET_DOCS
    ensure_bucket_exists(bucket)

    doc_id = uuid.uuid4().hex[:12]
    safe_filename = filename.replace("/", "_").replace("\\", "_")
    s3_key = f"{user_id}/{conversation_id}/{doc_id}_{safe_filename}"

    # Extract text from content
    extracted_text = extract_text_from_document(filename, data, content_type)

    # Upload to MinIO
    upload_file(bucket=bucket, key=s3_key, data=data, content_type=content_type)
    logger.info("Uploaded document '%s' to S3 key '%s' (%d bytes)", filename, s3_key, len(data))

    return s3_key, extracted_text


def upload_temp_download(
    user_segment: str,
    conversation_id: str,
    file_id: str,
    filename: str,
    data: bytes,
    content_type: str = "application/octet-stream",
) -> str:
    """Upload a generated downloadable file to MinIO under temp_down/<user>/<conv_id>/<file>."""
    bucket = config.MINIO_BUCKET_DOCS
    ensure_bucket_exists(bucket)

    prefix = (config.TEMP_DOWNLOAD_PREFIX or "temp_down").strip("/")
    safe_user = re.sub(r"[^a-zA-Z0-9._-]", "_", user_segment or "user")
    safe_conv = re.sub(r"[^a-zA-Z0-9._-]", "_", conversation_id or "conv")
    safe_file = re.sub(r"[^a-zA-Z0-9._-]", "_", os.path.basename(filename or "output.txt"))
    s3_key = f"{prefix}/{safe_user}/{safe_conv}/{file_id[:6]}_{safe_file}"

    upload_file(bucket=bucket, key=s3_key, data=data, content_type=content_type)
    logger.info("Uploaded temp download '%s' to MinIO key '%s' (%d bytes)", safe_file, s3_key, len(data))
    return s3_key


def list_objects_with_meta(bucket: str, prefix: str) -> list[dict]:
    """List all objects and LastModified timestamps under an S3 prefix."""
    client = _get_client()
    items: list[dict] = []
    token = None
    while True:
        params = {"Bucket": bucket, "Prefix": prefix}
        if token:
            params["ContinuationToken"] = token
        resp = client.list_objects_v2(**params)
        items.extend(resp.get("Contents") or [])
        if not resp.get("IsTruncated"):
            break
        token = resp.get("NextContinuationToken")
    return items


def delete_objects(bucket: str, keys: list[str]) -> int:
    """Batch-delete objects from MinIO in chunks of 1000. Returns deleted count."""
    if not keys:
        return 0
    client = _get_client()
    deleted = 0
    for i in range(0, len(keys), 1000):
        batch = [{"Key": k} for k in keys[i:i + 1000]]
        resp = client.delete_objects(Bucket=bucket, Delete={"Objects": batch, "Quiet": True})
        deleted += len(batch) - len(resp.get("Errors") or [])
    return deleted
