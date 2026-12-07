"""Role-based access control for the workspace."""

import os

from fastapi import HTTPException


def configured_admin_ids() -> frozenset[str]:
    return frozenset(
        uid.strip()
        for uid in os.getenv("ADMIN_USER_IDS", "").split(",")
        if uid.strip()
    )


def is_admin(user_id: str) -> bool:
    return user_id in configured_admin_ids()


def require_admin(user_id: str) -> None:
    if not is_admin(user_id):
        raise HTTPException(status_code=403, detail="Apenas administradores podem acessar este recurso")
