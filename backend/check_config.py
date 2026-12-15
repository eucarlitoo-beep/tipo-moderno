"""Validate production environment settings without printing secret values."""

import importlib.util
import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")


def validate_production_env(environ: dict[str, str]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    for key in ("MONGO_URL", "DB_NAME", "CLERK_PUBLISHABLE_KEY", "CLERK_SECRET_KEY", "ADMIN_USER_IDS"):
        if not environ.get(key, "").strip():
            errors.append(f"Variável obrigatória ausente: {key}")

    mongo_url = environ.get("MONGO_URL", "").strip()
    mongo = urlsplit(mongo_url)
    if mongo.scheme not in {"mongodb", "mongodb+srv"} or not mongo.hostname:
        if mongo_url:
            errors.append("MONGO_URL deve ser uma URL MongoDB válida")
    if mongo.hostname in {"localhost", "127.0.0.1", "0.0.0.0", "::1"}:
        errors.append("MONGO_URL aponta para localhost; configure o banco de produção")
    if environ.get("CLERK_PUBLISHABLE_KEY", "").strip() and not environ["CLERK_PUBLISHABLE_KEY"].startswith("pk_live_"):
        errors.append("CLERK_PUBLISHABLE_KEY não parece ser uma chave de produção pk_live_")
    if environ.get("CLERK_SECRET_KEY", "").strip() and not environ["CLERK_SECRET_KEY"].startswith("sk_live_"):
        errors.append("CLERK_SECRET_KEY não parece ser uma chave de produção sk_live_")

    origins = [origin.strip().rstrip("/") for origin in environ.get("CORS_ORIGINS", "").split(",") if origin.strip()]
    if not origins:
        errors.append("CORS_ORIGINS deve conter o domínio HTTPS do frontend")
    elif any(
        urlsplit(origin).scheme != "https" or not urlsplit(origin).hostname or urlsplit(origin).path
        for origin in origins
    ):
        errors.append("CORS_ORIGINS deve conter somente origens HTTPS explícitas")

    if not environ.get("REDIS_URL", "").strip():
        warnings.append("REDIS_URL ausente: execute uma única instância/worker para manter presença e chamadas consistentes")
    if not environ.get("TURN_URLS", "").strip() or not environ.get("TURN_USERNAME", "").strip() or not environ.get("TURN_CREDENTIAL", "").strip():
        warnings.append("TURN incompleto: chamadas podem falhar em redes restritivas")
    if not environ.get("VAPID_PUBLIC_KEY", "").strip() or not environ.get("VAPID_PRIVATE_KEY_PATH", "").strip():
        warnings.append("VAPID incompleto: notificações push offline não estarão disponíveis")
    if not environ.get("S3_BUCKET", "").strip():
        warnings.append("S3_BUCKET ausente: anexos serão armazenados no MongoDB")
    if not environ.get("EMERGENT_LLM_KEY", "").strip():
        warnings.append("EMERGENT_LLM_KEY ausente: recursos de IA e tradução automática ficam desativados")
    elif importlib.util.find_spec("emergentintegrations") is None:
        warnings.append("Integração Emergent não instalada: endpoints de IA não funcionarão mesmo com a chave configurada")

    return errors, warnings


def main() -> int:
    errors, warnings = validate_production_env(dict(os.environ))
    for warning in warnings:
        print(f"AVISO: {warning}")
    for error in errors:
        print(f"ERRO: {error}")
    if errors:
        print(f"Pré-checagem reprovada: {len(errors)} erro(s), {len(warnings)} aviso(s).")
        return 1
    print(f"Pré-checagem aprovada: configuração obrigatória presente; {len(warnings)} aviso(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
