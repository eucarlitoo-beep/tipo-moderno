"""WebSocket hub with local connections and optional Redis-backed fan-out/presence."""

import json
import logging
import os
import secrets
import asyncio
import time
from typing import Iterable, Optional

from fastapi import WebSocket
from lib.permissions import configured_admin_ids

logger = logging.getLogger(__name__)


class Hub:
    def __init__(self) -> None:
        self.conns: dict[str, set[WebSocket]] = {}
        self.call_rooms: dict[str, set[str]] = {}
        self.redis = None
        self.pubsub = None
        self.listener: asyncio.Task | None = None
        self.presence_task: asyncio.Task | None = None
        self.worker_id = secrets.token_hex(8)

    async def start(self) -> None:
        url = os.getenv("REDIS_URL", "").strip()
        if not url or self.redis is not None:
            return
        try:
            from redis.asyncio import Redis
            self.redis = Redis.from_url(url, decode_responses=True, socket_connect_timeout=2)
            await self.redis.ping()
            self.pubsub = self.redis.pubsub()
            await self.pubsub.subscribe("nexus:realtime")
            self.listener = asyncio.create_task(self._listen())
            self.presence_task = asyncio.create_task(self._presence_loop())
        except Exception:
            logger.exception("Redis indisponível; realtime ficará local a este worker")
            self.redis = self.pubsub = None

    async def stop(self) -> None:
        if self.presence_task:
            self.presence_task.cancel()
            await asyncio.gather(self.presence_task, return_exceptions=True)
            self.presence_task = None
        if self.listener:
            self.listener.cancel()
            await asyncio.gather(self.listener, return_exceptions=True)
            self.listener = None
        if self.pubsub:
            await self.pubsub.aclose()
            self.pubsub = None
        if self.redis:
            await self.redis.aclose()
            self.redis = None

    async def _publish(self, envelope: dict) -> None:
        if self.redis:
            try:
                await self.redis.publish("nexus:realtime", json.dumps({**envelope, "origin": self.worker_id}))
            except Exception:
                logger.exception("Falha ao publicar evento realtime no Redis")

    async def _listen(self) -> None:
        try:
            async for event in self.pubsub.listen():
                if event.get("type") != "message":
                    continue
                try:
                    envelope = json.loads(event["data"])
                    if envelope.get("origin") == self.worker_id:
                        continue
                    action = envelope.get("action")
                    if action == "close_user":
                        await self._close_local(envelope["user_id"], envelope.get("code", 4403))
                    elif action == "event":
                        await self._deliver(envelope["payload"], envelope.get("user_ids"), envelope.get("exclude"))
                except (ValueError, KeyError, TypeError):
                    logger.warning("Evento Redis realtime inválido")
        except asyncio.CancelledError:
            raise

    async def _close_local(self, uid: str, code: int = 4403) -> None:
        for ws in list(self.conns.get(uid, ())):
            try:
                await ws.close(code=code)
            except Exception:
                logger.debug("ws close failed for %s", uid)

    async def join_call(self, uid: str, channel_id: str, ws: WebSocket) -> list[str]:
        if self.redis:
            key = f"nexus:call:{channel_id}"
            script = "local n=redis.call('SCARD',KEYS[1]); if redis.call('SISMEMBER',KEYS[1],ARGV[1])==1 then return 1 end; if n>=8 then return 0 end; redis.call('SADD',KEYS[1],ARGV[1]); redis.call('EXPIRE',KEYS[1],7200); return 1"
            accepted = await self.redis.eval(script, 1, key, uid)
            if not accepted:
                raise ValueError("call_full")
            members = {value.decode() if isinstance(value, bytes) else value for value in await self.redis.smembers(key)}
        else:
            members = self.call_rooms.setdefault(channel_id, set())
            if uid not in members and len(members) >= 8:
                raise ValueError("call_full")
        peers = sorted(members - {uid})
        if not self.redis:
            members.add(uid)
        await ws.send_text(json.dumps({"type": "call.joined", "channel_id": channel_id, "peers": peers}))
        await self.send({"type": "call.peer_joined", "channel_id": channel_id, "user_id": uid}, peers)
        return peers

    async def leave_call(self, uid: str, channel_id: str) -> None:
        if self.redis:
            key = f"nexus:call:{channel_id}"
            was_member = bool(await self.redis.sismember(key, uid))
            await self.redis.srem(key, uid)
            members = {value.decode() if isinstance(value, bytes) else value for value in await self.redis.smembers(key)}
        else:
            members = self.call_rooms.get(channel_id)
            was_member = bool(members and uid in members)
        if not was_member:
            return
        if not self.redis:
            members.discard(uid)
        if not members:
            if not self.redis:
                self.call_rooms.pop(channel_id, None)
            return
        await self.send({"type": "call.peer_left", "channel_id": channel_id, "user_id": uid}, members)

    async def relay_call(self, uid: str, channel_id: str, target: str, signal: dict) -> None:
        if self.redis:
            raw_members = await self.redis.smembers(f"nexus:call:{channel_id}")
            members = {value.decode() if isinstance(value, bytes) else value for value in raw_members}
        else:
            members = self.call_rooms.get(channel_id, set())
        if uid in members and target in members and isinstance(signal, dict):
            await self.send({"type": "call.signal", "channel_id": channel_id, "from_user_id": uid, "signal": signal}, [target])

    def online_ids(self) -> set[str]:
        return {uid for uid, socks in self.conns.items() if socks}

    async def all_online_ids(self) -> set[str]:
        online = self.online_ids()
        if not self.redis:
            return online
        now = time.time()
        try:
            await self._prune_presence(now, announce=True)
            online.update(self._text(value) for value in await self.redis.smembers("nexus:online-users"))
            return online
        except Exception:
            logger.exception("Falha ao consultar presença distribuída; usando conexões locais")
            return online

    async def is_online(self, uid: str) -> bool:
        if self.conns.get(uid):
            return True
        if not self.redis:
            return False
        key = f"nexus:presence:{uid}"
        now = time.time()
        try:
            await self.redis.zremrangebyscore(key, "-inf", now)
            return bool(await self.redis.zcard(key))
        except Exception:
            logger.exception("Falha ao consultar presença de %s", uid)
            return False

    @staticmethod
    def _text(value: str | bytes) -> str:
        return value.decode() if isinstance(value, bytes) else value

    async def _prune_presence(self, now: float, *, announce: bool) -> None:
        for raw_uid in await self.redis.smembers("nexus:online-users"):
            uid = self._text(raw_uid)
            key = f"nexus:presence:{uid}"
            script = "local k=KEYS[1]; local now=tonumber(ARGV[1]); redis.call('ZREMRANGEBYSCORE',k,'-inf',now); local n=redis.call('ZCARD',k); if n==0 then redis.call('DEL',k); return redis.call('SREM','nexus:online-users',ARGV[2]); end; return 0"
            if int(await self.redis.eval(script, 1, key, now, uid)) == 1:
                if announce:
                    await self.send({"type": "presence", "user_id": uid, "online": False})

    async def _presence_loop(self) -> None:
        while True:
            try:
                now = time.time()
                for uid in list(self.conns):
                    key = f"nexus:presence:{uid}"
                    await self.redis.zadd(key, {self.worker_id: now + 45})
                    await self.redis.expire(key, 60)
                    await self.redis.sadd("nexus:online-users", uid)
                await self._prune_presence(now, announce=True)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Falha ao atualizar presença distribuída")
            await asyncio.sleep(15)

    async def connect(self, uid: str, ws: WebSocket) -> bool:
        """Register a socket; returns True when the user just came online."""
        first = not self.conns.get(uid)
        self.conns.setdefault(uid, set()).add(ws)
        if first and self.redis:
            now = time.time()
            key = f"nexus:presence:{uid}"
            script = "local k=KEYS[1]; local now=tonumber(ARGV[1]); redis.call('ZREMRANGEBYSCORE',k,'-inf',now); local n=redis.call('ZCARD',k); redis.call('ZADD',k,now+45,ARGV[2]); redis.call('EXPIRE',k,60); redis.call('SADD','nexus:online-users',ARGV[3]); return n"
            try:
                was_online = int(await self.redis.eval(script, 1, key, now, self.worker_id, uid)) > 0
                return not was_online
            except Exception:
                logger.exception("Falha ao registrar presença distribuída de %s", uid)
        return first

    async def disconnect(self, uid: str, ws: WebSocket) -> bool:
        """Unregister a socket; returns True when the user just went offline."""
        socks = self.conns.get(uid, set())
        socks.discard(ws)
        if not socks:
            self.conns.pop(uid, None)
            if self.redis:
                key = f"nexus:presence:{uid}"
                try:
                    now = time.time()
                    script = "local k=KEYS[1]; local now=tonumber(ARGV[1]); redis.call('ZREM',k,ARGV[2]); redis.call('ZREMRANGEBYSCORE',k,'-inf',now); if redis.call('ZCARD',k)>0 then return 0 end; redis.call('DEL',k); return redis.call('SREM','nexus:online-users',ARGV[3])"
                    went_offline = int(await self.redis.eval(script, 1, key, now, self.worker_id, uid)) == 1
                    return went_offline
                except Exception:
                    logger.exception("Falha ao remover presença distribuída de %s", uid)
            return True
        return False

    async def close_user(self, uid: str, code: int = 4403) -> None:
        """Close every active connection when an administrator disables an account."""
        await self._close_local(uid, code)
        await self._publish({"action": "close_user", "user_id": uid, "code": code})

    async def send(self, payload: dict, user_ids: Optional[Iterable[str]] = None, exclude: Optional[str] = None) -> None:
        """Send to the given users (None = everyone online), skipping `exclude`."""
        ids = None if user_ids is None else list(set(user_ids))
        await self._deliver(payload, ids, exclude)
        await self._publish({"action": "event", "payload": payload, "user_ids": ids, "exclude": exclude})

    async def _deliver(self, payload: dict, user_ids: Optional[Iterable[str]], exclude: Optional[str]) -> None:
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
    if channel.get("is_dm"):
        return list(set(channel.get("members", [])) | set(configured_admin_ids()))
    if channel.get("is_private"):
        return list({channel.get("created_by", "")} | set(configured_admin_ids()))
    return None


async def broadcast_channel(channel: dict, payload: dict, exclude: Optional[str] = None) -> None:
    await hub.send(payload, audience(channel), exclude)
