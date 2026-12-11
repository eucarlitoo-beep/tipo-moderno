"""WebSocket endpoint: /api/ws?token=<clerk session jwt>. Presence + typing + server-pushed chat events."""

import json
import logging

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from clerk_auth import verify_session_token
from lib.db import db
from lib.permissions import is_admin
from lib.realtime import broadcast_channel, hub

router = APIRouter()
logger = logging.getLogger(__name__)


@router.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    token = ws.query_params.get("token", "")
    try:
        claims = await run_in_threadpool(verify_session_token, token)
    except HTTPException:
        await ws.close(code=4401)
        return
    uid = claims["sub"]
    profile = await db.users.find_one({"user_id": uid}, {"_id": 0, "disabled": 1})
    if profile and profile.get("disabled"):
        await ws.close(code=4403)
        return
    await ws.accept()
    if await hub.connect(uid, ws):
        await hub.send({"type": "presence", "user_id": uid, "online": True}, exclude=uid)
    await ws.send_text(json.dumps({"type": "hello", "online": sorted(hub.online_ids())}))
    call_rooms: set[str] = set()
    try:
        while True:
            raw = await ws.receive_text()
            if len(raw) > 100_000:
                continue
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            kind = data.get("type")
            if kind == "ping":
                await ws.send_text(json.dumps({"type": "pong"}))
            elif kind == "typing" and isinstance(data.get("channel_id"), str):
                ch = await db.channels.find_one({"id": data["channel_id"]}, {"_id": 0})
                if ch and (not (ch.get("is_private") or ch.get("is_dm")) or is_admin(uid) or uid in ch.get("members", [])):
                    await broadcast_channel(ch, {
                        "type": "typing", "channel_id": ch["id"], "user_id": uid,
                        "parent_id": data.get("parent_id"),
                    }, exclude=uid)
            elif kind in {"call.join", "call.leave", "call.signal"} and isinstance(data.get("channel_id"), str):
                channel_id = data["channel_id"]
                ch = await db.channels.find_one({"id": channel_id}, {"_id": 0})
                if not ch or ((ch.get("is_private") or ch.get("is_dm")) and not is_admin(uid) and uid not in ch.get("members", [])):
                    await ws.send_text(json.dumps({"type": "call.error", "message": "Sem acesso a este canal"}))
                    continue
                if kind == "call.join":
                    try:
                        peers = await hub.join_call(uid, channel_id, ws)
                        call_rooms.add(channel_id)
                        if not peers:
                            await hub.send({"type": "call.started", "channel_id": channel_id, "user_id": uid, "media": data.get("media", "audio")}, set(ch.get("members", [])) - {uid})
                    except ValueError:
                        await ws.send_text(json.dumps({"type": "call.error", "message": "A chamada já atingiu o limite de 8 pessoas"}))
                elif kind == "call.leave":
                    await hub.leave_call(uid, channel_id)
                    call_rooms.discard(channel_id)
                elif isinstance(data.get("target_user_id"), str):
                    await hub.relay_call(uid, channel_id, data["target_user_id"], data.get("signal", {}))
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # never let one socket crash the worker
        logger.info("ws closed for %s: %s", uid, exc)
    finally:
        for channel_id in call_rooms:
            await hub.leave_call(uid, channel_id)
        if hub.disconnect(uid, ws):
            await hub.send({"type": "presence", "user_id": uid, "online": False})
