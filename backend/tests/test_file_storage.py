import pytest

from lib import file_storage


@pytest.mark.asyncio
async def test_file_storage_uses_mongodb_when_s3_is_not_configured(monkeypatch):
    monkeypatch.delenv("S3_BUCKET", raising=False)

    stored = await file_storage.store_file("file-1", b"payload", "application/octet-stream")

    assert stored == {"storage_backend": "mongodb", "data": b"payload"}
    assert await file_storage.load_file({"storage_backend": "mongodb", **stored}) == b"payload"


@pytest.mark.asyncio
async def test_file_storage_uses_configured_s3_bucket(monkeypatch):
    monkeypatch.setenv("S3_BUCKET", "nexus-uploads")

    class Body:
        def read(self):
            return b"payload"

    class FakeS3:
        def __init__(self):
            self.upload = None

        def put_object(self, **kwargs):
            self.upload = kwargs

        def get_object(self, **kwargs):
            assert kwargs == {"Bucket": "nexus-uploads", "Key": "files/file-2"}
            return {"Body": Body()}

    client = FakeS3()
    monkeypatch.setattr(file_storage, "_client", lambda: client)

    stored = await file_storage.store_file("file-2", b"payload", "image/png")
    assert stored == {"storage_backend": "s3", "object_key": "files/file-2"}
    assert client.upload == {
        "Bucket": "nexus-uploads",
        "Key": "files/file-2",
        "Body": b"payload",
        "ContentType": "image/png",
    }
    assert await file_storage.load_file({"id": "file-2", **stored}) == b"payload"
