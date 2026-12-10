"""Runtime configuration validation shared by the API bootstrap and unit tests."""

from collections.abc import Mapping


def configured_cors_origins(environ: Mapping[str, str]) -> list[str]:
    """Return explicit browser origins; never silently enable wildcard CORS."""
    raw = environ.get("CORS_ORIGINS", "").strip()
    if not raw and environ.get("CLERK_PUBLISHABLE_KEY", "").startswith("pk_live_"):
        raise RuntimeError("CORS_ORIGINS é obrigatório em produção; configure o domínio do frontend.")
    raw = raw or "http://localhost:3000"
    origins = [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]
    if not origins or "*" in origins:
        raise RuntimeError("Configure CORS_ORIGINS com origens explícitas; curingas não são permitidos.")
    return origins
