"""Role-based access control for the workspace."""

import os
import asyncio
import logging

from fastapi import HTTPException

logger = logging.getLogger(__name__)
_DYNAMIC_ADMIN_IDS: set[str] = set()


def configured_admin_ids() -> frozenset[str]:
    configured = frozenset(
        uid.strip()
        for uid in os.getenv("ADMIN_USER_IDS", "").split(",")
        if uid.strip()
    )
    return configured | frozenset(_DYNAMIC_ADMIN_IDS)


def environment_admin_ids() -> frozenset[str]:
    return frozenset(uid.strip() for uid in os.getenv("ADMIN_USER_IDS", "").split(",") if uid.strip())


def replace_dynamic_admin_ids(user_ids: set[str]) -> None:
    _DYNAMIC_ADMIN_IDS.clear()
    _DYNAMIC_ADMIN_IDS.update(user_ids)


async def refresh_dynamic_admin_ids() -> None:
    from lib.db import db

    docs = await db.users.find({"role": "admin"}, {"_id": 0, "user_id": 1}).to_list(10000)
    replace_dynamic_admin_ids({doc["user_id"] for doc in docs if doc.get("user_id")})


async def dynamic_admin_sync_loop() -> None:
    while True:
        try:
            await refresh_dynamic_admin_ids()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Falha ao atualizar papéis administrativos")
        await asyncio.sleep(15)


def is_admin(user_id: str) -> bool:
    return user_id in configured_admin_ids()


def require_admin(user_id: str) -> None:
    if not is_admin(user_id):
        raise HTTPException(status_code=403, detail="Apenas administradores podem acessar este recurso")
