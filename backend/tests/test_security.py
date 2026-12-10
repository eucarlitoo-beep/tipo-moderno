import base64

import jwt
import pytest
from fastapi import HTTPException

import clerk_auth
from lib.config import configured_cors_origins
from lib.uploads import MAX_FILE_BYTES, read_limited_upload, safe_content_type


def publishable_key(domain: str = "example.clerk.accounts.dev") -> str:
    encoded = base64.urlsafe_b64encode(f"{domain}$".encode()).decode().rstrip("=")
    return f"pk_test_{encoded}"


def test_clerk_issuer_is_derived_from_publishable_key(monkeypatch):
    monkeypatch.setenv("CLERK_PUBLISHABLE_KEY", publishable_key())
    monkeypatch.delenv("CLERK_JWT_ISSUER", raising=False)

    assert clerk_auth._jwt_issuer() == "https://example.clerk.accounts.dev"


def test_clerk_issuer_can_be_explicitly_overridden(monkeypatch):
    monkeypatch.setenv("CLERK_PUBLISHABLE_KEY", publishable_key())
    monkeypatch.setenv("CLERK_JWT_ISSUER", "https://auth.example.com/")

    assert clerk_auth._jwt_issuer() == "https://auth.example.com"


def test_invalid_clerk_issuer_override_is_rejected(monkeypatch):
    monkeypatch.setenv("CLERK_JWT_ISSUER", "http://auth.example.com")

    with pytest.raises(HTTPException) as exc:
        clerk_auth._jwt_issuer()
    assert exc.value.status_code == 503


def test_session_verification_passes_expected_issuer_to_jwt(monkeypatch):
    monkeypatch.setenv("CLERK_PUBLISHABLE_KEY", publishable_key())
    monkeypatch.setenv("CLERK_SECRET_KEY", "sk_test_placeholder")
    monkeypatch.delenv("CLERK_JWT_ISSUER", raising=False)
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000")

    class Key:
        key = "public-key"

    class Jwks:
        def get_signing_key_from_jwt(self, _token):
            return Key()

    captured = {}

    def decode(_token, **kwargs):
        captured.update(kwargs)
        return {"sub": "user_test"}

    monkeypatch.setattr(clerk_auth, "_jwks_client", lambda _secret: Jwks())
    monkeypatch.setattr(clerk_auth.jwt, "decode", decode)

    assert clerk_auth.verify_session_token("token") == {"sub": "user_test"}
    assert captured["issuer"] == "https://example.clerk.accounts.dev"


def test_session_verification_rejects_untrusted_authorized_party(monkeypatch):
    monkeypatch.setenv("CLERK_PUBLISHABLE_KEY", publishable_key())
    monkeypatch.setenv("CLERK_SECRET_KEY", "sk_test_placeholder")
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example.com")

    class Key:
        key = "public-key"

    class Jwks:
        def get_signing_key_from_jwt(self, _token):
            return Key()

    monkeypatch.setattr(clerk_auth, "_jwks_client", lambda _secret: Jwks())
    monkeypatch.setattr(
        clerk_auth.jwt, "decode", lambda *_args, **_kwargs: {"sub": "user_test", "azp": "https://evil.example"}
    )

    with pytest.raises(HTTPException) as exc:
        clerk_auth.verify_session_token("token")
    assert exc.value.status_code == 401


def test_cors_requires_explicit_origins():
    assert configured_cors_origins({"CORS_ORIGINS": "https://app.example.com, http://localhost:3000"}) == [
        "https://app.example.com", "http://localhost:3000"
    ]

    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        configured_cors_origins({"CORS_ORIGINS": "*"})


def test_cors_defaults_to_local_frontend_only():
    assert configured_cors_origins({}) == ["http://localhost:3000"]


def test_production_requires_explicit_cors_origins():
    with pytest.raises(RuntimeError, match="obrigatório em produção"):
        configured_cors_origins({"CLERK_PUBLISHABLE_KEY": "pk_live_example"})


def test_only_signature_verified_raster_images_are_inline():
    assert safe_content_type(b"\x89PNG\r\n\x1a\nrest") == "image/png"
    assert safe_content_type(b"GIF89a-rest") == "image/gif"
    assert safe_content_type(b"RIFF\x00\x00\x00\x00WEBP-rest") == "image/webp"
    assert safe_content_type(b"<svg xmlns='http://www.w3.org/2000/svg'>") == "application/octet-stream"
    assert safe_content_type(b"<html>not an image</html>") == "application/octet-stream"


@pytest.mark.asyncio
async def test_upload_is_read_only_to_limit_plus_one_byte():
    class FakeUpload:
        requested_size = None

        async def read(self, size=-1):
            self.requested_size = size
            return b"x" * size

    upload = FakeUpload()
    with pytest.raises(HTTPException) as exc:
        await read_limited_upload(upload)

    assert exc.value.status_code == 413
    assert upload.requested_size == MAX_FILE_BYTES + 1
