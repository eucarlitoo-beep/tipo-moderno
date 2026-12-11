import pytest
from fastapi import HTTPException

from lib.permissions import is_admin, replace_dynamic_admin_ids, require_admin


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


def test_database_managed_admin_role_can_be_refreshed(monkeypatch):
    monkeypatch.delenv("ADMIN_USER_IDS", raising=False)
    replace_dynamic_admin_ids({"db-admin"})
    assert is_admin("db-admin")
    replace_dynamic_admin_ids(set())
    assert not is_admin("db-admin")


@pytest.mark.asyncio
async def test_rate_limit_rejects_requests_over_limit(monkeypatch):
    from lib import rate_limit

    monkeypatch.delenv("REDIS_URL", raising=False)
    rate_limit._windows.clear()
    await rate_limit.enforce_user_limit("limited-user", limit=1, window_seconds=60)
    with pytest.raises(HTTPException) as exc:
        await rate_limit.enforce_user_limit("limited-user", limit=1, window_seconds=60)
    assert exc.value.status_code == 429
