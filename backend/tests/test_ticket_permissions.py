import pytest
from fastapi import HTTPException

from lib.permissions import is_admin, replace_dynamic_admin_ids, require_admin
from models.extras import PushSubscriptionIn
from lib.realtime import Hub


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


def test_push_subscription_requires_https_and_encryption_keys():
    valid = {
        "endpoint": "https://fcm.googleapis.com/fcm/send/subscription-1",
        "keys": {"p256dh": "public-key", "auth": "auth-secret"},
    }
    assert PushSubscriptionIn.model_validate(valid).endpoint.scheme == "https"
    with pytest.raises(ValueError, match="HTTPS"):
        PushSubscriptionIn.model_validate({**valid, "endpoint": "http://push.example.com/subscription/1"})
    with pytest.raises(ValueError, match="Chaves"):
        PushSubscriptionIn.model_validate({**valid, "keys": {"p256dh": "", "auth": ""}})


@pytest.mark.asyncio
async def test_realtime_hub_fans_out_to_selected_users_only():
    class Socket:
        def __init__(self):
            self.messages = []

        async def send_text(self, message):
            self.messages.append(message)

    hub = Hub()
    one, two, three = Socket(), Socket(), Socket()
    hub.conns = {"one": {one}, "two": {two}, "three": {three}}
    await hub.send({"type": "test.event"}, ["one", "two"], exclude="two")
    assert one.messages == ['{"type": "test.event"}']
    assert not two.messages and not three.messages


@pytest.mark.asyncio
async def test_call_room_enforces_eight_participant_limit():
    class Socket:
        async def send_text(self, _message):
            return None

    hub = Hub()
    socket = Socket()
    for index in range(8):
        await hub.join_call(f"user-{index}", "channel", socket)
    with pytest.raises(ValueError, match="call_full"):
        await hub.join_call("user-9", "channel", socket)
