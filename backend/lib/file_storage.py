"""Optional S3-compatible object storage with MongoDB binary fallback."""

import asyncio
import logging
import os

logger = logging.getLogger(__name__)


def _bucket() -> str:
    return os.getenv("S3_BUCKET", "").strip()


def _client():
    import boto3

    endpoint = os.getenv("S3_ENDPOINT_URL", "").strip() or None
    region = os.getenv("S3_REGION", "").strip() or None
    return boto3.client("s3", endpoint_url=endpoint, region_name=region)


async def store_file(file_id: str, data: bytes, content_type: str) -> dict:
    bucket = _bucket()
    if not bucket:
        return {"storage_backend": "mongodb", "data": data}

    key = f"files/{file_id}"
    try:
        await asyncio.to_thread(
            _client().put_object,
            Bucket=bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
    except Exception as exc:
        logger.exception("S3 upload failed for file %s", file_id)
        raise RuntimeError("O armazenamento de arquivos está indisponível") from exc
    return {"storage_backend": "s3", "object_key": key}


async def load_file(doc: dict) -> bytes:
    if doc.get("storage_backend") != "s3":
        return bytes(doc.get("data", b""))

    bucket = _bucket()
    if not bucket:
        raise RuntimeError("S3_BUCKET não está configurado para ler este arquivo")
    try:
        result = await asyncio.to_thread(
            _client().get_object,
            Bucket=bucket,
            Key=doc["object_key"],
        )
        return await asyncio.to_thread(result["Body"].read)
    except Exception as exc:
        logger.exception("S3 download failed for file %s", doc.get("id", "unknown"))
        raise RuntimeError("O armazenamento de arquivos está indisponível") from exc


async def discard_file(storage: dict) -> None:
    """Best-effort cleanup for an object uploaded before its Mongo metadata failed."""
    if storage.get("storage_backend") != "s3" or not _bucket():
        return
    try:
        await asyncio.to_thread(
            _client().delete_object,
            Bucket=_bucket(),
            Key=storage["object_key"],
        )
    except Exception:
        logger.exception("S3 cleanup failed for object %s", storage.get("object_key", "unknown"))
