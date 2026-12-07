import pytest
from fastapi import HTTPException

from lib.permissions import is_admin, require_admin


def test_users_are_not_admin_by_default(monkeypatch):
    monkeypatch.delenv("ADMIN_USER_IDS", raising=False)
    assert not is_admin("user-1")
    with pytest.raises(HTTPException) as exc:
        require_admin("user-1")
    assert exc.value.status_code == 403


def test_configured_admin_has_admin_role(monkeypatch):
    monkeypatch.setenv("ADMIN_USER_IDS", "user-1, user-2")
    assert is_admin("user-2")
    require_admin("user-2")


def test_non_admin_is_rejected(monkeypatch):
    monkeypatch.setenv("ADMIN_USER_IDS", "user-1")
    with pytest.raises(HTTPException) as exc:
        require_admin("user-2")
    assert exc.value.status_code == 403
