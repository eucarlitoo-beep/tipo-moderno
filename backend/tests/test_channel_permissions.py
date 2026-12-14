import pytest
from fastapi import HTTPException

from models.chat import ChannelUpdate
from lib.permissions import can_access_channel, replace_dynamic_admin_ids, require_channel_open
from lib.realtime import audience


def test_private_channel_access_is_creator_and_admin_only(monkeypatch):
    monkeypatch.setenv("ADMIN_USER_IDS", "site-admin")
    replace_dynamic_admin_ids(set())
    channel = {"is_private": True, "is_dm": False, "created_by": "creator", "members": ["creator", "invited"]}

    assert can_access_channel(channel, "creator")
    assert can_access_channel(channel, "site-admin")
    assert not can_access_channel(channel, "invited")
    assert not can_access_channel(channel, "outsider")


def test_dm_access_remains_limited_to_participants_or_admin(monkeypatch):
    monkeypatch.setenv("ADMIN_USER_IDS", "site-admin")
    channel = {"is_private": True, "is_dm": True, "created_by": "one", "members": ["one", "two"]}

    assert can_access_channel(channel, "one")
    assert can_access_channel(channel, "two")
    assert can_access_channel(channel, "site-admin")
    assert not can_access_channel(channel, "outsider")


def test_closed_channel_rejects_interactions_except_for_admin(monkeypatch):
    monkeypatch.setenv("ADMIN_USER_IDS", "site-admin")
    channel = {"is_closed": True}

    with pytest.raises(HTTPException) as exc:
        require_channel_open(channel, "member")
    assert exc.value.status_code == 409
    require_channel_open(channel, "site-admin")


def test_private_channel_realtime_events_exclude_invited_users(monkeypatch):
    monkeypatch.setenv("ADMIN_USER_IDS", "site-admin")
    channel = {"is_private": True, "is_dm": False, "created_by": "creator", "members": ["creator", "invited"]}

    assert set(audience(channel) or []) == {"creator", "site-admin"}


def test_channel_update_supports_partial_changes_without_clearing_topic():
    change = ChannelUpdate.model_validate({"is_closed": True})

    assert change.model_dump(exclude_unset=True) == {"is_closed": True}
