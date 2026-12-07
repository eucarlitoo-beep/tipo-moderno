import pytest
from fastapi import HTTPException

from lib.ticket_permissions import require_ticket_admin


def test_ticket_admin_requires_explicit_configuration(monkeypatch):
    monkeypatch.delenv("TICKET_ADMIN_USER_IDS", raising=False)
    with pytest.raises(HTTPException) as exc:
        require_ticket_admin("user-1")
    assert exc.value.status_code == 403


def test_ticket_admin_accepts_configured_user(monkeypatch):
    monkeypatch.setenv("TICKET_ADMIN_USER_IDS", "user-1, user-2")
    require_ticket_admin("user-2")


def test_ticket_admin_rejects_unconfigured_user(monkeypatch):
    monkeypatch.setenv("TICKET_ADMIN_USER_IDS", "user-1")
    with pytest.raises(HTTPException) as exc:
        require_ticket_admin("user-2")
    assert exc.value.status_code == 403
