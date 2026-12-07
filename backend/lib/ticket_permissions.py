"""Authorization helpers for ticket administration."""

import os

from fastapi import HTTPException


def require_ticket_admin(user_id: str) -> None:
    """Require an explicitly configured ticket administrator."""
    admin_ids = {
        uid.strip()
        for uid in os.getenv("TICKET_ADMIN_USER_IDS", "").split(",")
        if uid.strip()
    }
    if user_id not in admin_ids:
        raise HTTPException(status_code=403, detail="Apenas administradores podem gerenciar chamados")
