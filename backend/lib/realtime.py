"""In-process WebSocket hub: presence + fan-out of chat events (single uvicorn worker)."""

import json
import logging
from typing import Iterable, Optional

from fastapi import WebSocket
from lib.permissions import configured_admin_ids

logger = logging.getLogger(__name__)


class Hub:
    def __init__(self) -> None:
        self.conns: dict[str, set[WebSocket]] = {}
        self.call_rooms: dict[str, set[str]] = {}

    async def join_call(self, uid: str, channel_id: str, ws: WebSocket) -> list[str]:
        members = self.call_rooms.setdefault(channel_id, set())
        if uid not in members and len(members) >= 8:
            raise ValueError("call_full")
        peers = sorted(members - {uid})
        members.add(uid)
        await ws.send_text(json.dumps({"type": "call.joined", "channel_id": channel_id, "peers": peers}))
        await self.send({"type": "call.peer_joined", "channel_id": channel_id, "user_id": uid}, peers)
        return peers

    async def leave_call(self, uid: str, channel_id: str) -> None:
        members = self.call_rooms.get(channel_id)
        if not members or uid not in members:
            return
        members.discard(uid)
        if not members:
            self.call_rooms.pop(channel_id, None)
            return
        await self.send({"type": "call.peer_left", "channel_id": channel_id, "user_id": uid}, members)

    async def relay_call(self, uid: str, channel_id: str, target: str, signal: dict) -> None:
        members = self.call_rooms.get(channel_id, set())
        if uid in members and target in members and isinstance(signal, dict):
            await self.send({"type": "call.signal", "channel_id": channel_id, "from_user_id": uid, "signal": signal}, [target])

    def online_ids(self) -> set[str]:
        return {uid for uid, socks in self.conns.items() if socks}

    def is_online(self, uid: str) -> bool:
        return bool(self.conns.get(uid))

    async def connect(self, uid: str, ws: WebSocket) -> bool:
        """Register a socket; returns True when the user just came online."""
        first = not self.conns.get(uid)
        self.conns.setdefault(uid, set()).add(ws)
        return first

    def disconnect(self, uid: str, ws: WebSocket) -> bool:
        """Unregister a socket; returns True when the user just went offline."""
        socks = self.conns.get(uid, set())
        socks.discard(ws)
        if not socks:
            self.conns.pop(uid, None)
            return True
        return False

    async def close_user(self, uid: str, code: int = 4403) -> None:
        """Close every active connection when an administrator disables an account."""
        for ws in list(self.conns.get(uid, ())):
            try:
                await ws.close(code=code)
            except Exception:
                logger.debug("ws close failed for %s", uid)

    async def send(self, payload: dict, user_ids: Optional[Iterable[str]] = None, exclude: Optional[str] = None) -> None:
        """Send to the given users (None = everyone online), skipping `exclude`."""
        data = json.dumps(payload)
        targets = list(self.conns.keys()) if user_ids is None else list(set(user_ids))
        for uid in targets:
            if uid == exclude:
                continue
            for ws in list(self.conns.get(uid, ())):
                try:
                    await ws.send_text(data)
                except Exception:  # dead socket — the receive loop cleans it up
                    logger.debug("ws send failed for %s", uid)


hub = Hub()


def audience(channel: dict) -> Optional[list[str]]:
    """Who may receive events for a channel: None for public channels (everyone)."""
    if channel.get("is_private") or channel.get("is_dm"):
        return list(set(channel.get("members", [])) | set(configured_admin_ids()))
    return None


async def broadcast_channel(channel: dict, payload: dict, exclude: Optional[str] = None) -> None:
    await hub.send(payload, audience(channel), exclude)
