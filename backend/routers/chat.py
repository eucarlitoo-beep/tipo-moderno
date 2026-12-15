"""Workspace REST API: users, channels, DMs, messages, threads, reactions, pins, files, search."""

import re
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile

from lib.auth import current_user, unique_handle
from lib.db import db
from lib.file_storage import discard_file, load_file, store_file
from lib.permissions import can_access_channel, environment_admin_ids, is_admin, refresh_dynamic_admin_ids, require_admin, require_channel_open
from lib.realtime import broadcast_channel, hub
from lib.uploads import read_limited_upload, safe_content_type
from routers.gifs import is_giphy_url
from models.chat import (
    AdminUserAccessUpdate, AdminUserOut, AdminUserRoleUpdate, CanvasUpdate, ChannelCreate, ChannelOut, ChannelUpdate, DMCreate, FileMeta, MessageCreate, MessageEdit, PresenceStatusIn, ProfilePreferencesIn,
    MessageOut, ReactionIn, SearchOut, StatusIn, SyncIn, ThreadOut, UserOut,
)

router = APIRouter()

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def user_out(doc: dict, online_ids: set[str] | None = None) -> UserOut:
    return UserOut(**{
        **doc,
        "is_admin": is_admin(doc["user_id"]),
        "online": doc["user_id"] in (online_ids or set()) or bool(doc.get("always_online")),
    })


def can_access(channel: dict, uid: str) -> bool:
    return can_access_channel(channel, uid)


async def get_channel_for(channel_id: str, uid: str) -> dict:
    ch = await db.channels.find_one({"id": channel_id}, {"_id": 0})
    if not ch or not can_access(ch, uid):
        raise HTTPException(status_code=404, detail="Canal não encontrado")
    return ch


async def get_message_for(message_id: str, uid: str) -> tuple[dict, dict]:
    msg = await db.messages.find_one({"id": message_id}, {"_id": 0})
    if not msg:
        raise HTTPException(status_code=404, detail="Mensagem não encontrada")
    ch = await get_channel_for(msg["channel_id"], uid)
    return msg, ch


async def extract_mentions(text: str) -> list[str]:
    handles = set(re.findall(r"@([a-z0-9][a-z0-9._-]*)", text.lower()))
    if not handles:
        return []
    handles = {h.rstrip(".") for h in handles}
    docs = await db.users.find({"handle": {"$in": list(handles)}}, {"_id": 0, "user_id": 1}).to_list(100)
    return [d["user_id"] for d in docs]


async def emit_message(ch: dict, event: str, msg: dict) -> None:
    await broadcast_channel(ch, {"type": event, "channel_id": ch["id"], "message": MessageOut(**msg).model_dump()})


# ---------------------------------------------------------------- me / users
@router.get("/me", response_model=UserOut)
async def get_me(me: dict = Depends(current_user)):
    return user_out(me, await hub.all_online_ids())


@router.post("/me/sync", response_model=UserOut)
async def sync_me(body: SyncIn, me: dict = Depends(current_user)):
    update = {"name": body.name.strip(), "email": body.email, "avatar_url": body.avatar_url}
    if me["handle"].startswith("membro.") or me["name"] != update["name"]:
        update["handle"] = await unique_handle(update["name"], me["user_id"])
    await db.users.update_one({"user_id": me["user_id"]}, {"$set": update})
    doc = {**me, **update}
    online_ids = await hub.all_online_ids()
    public_user = user_out(doc, online_ids).model_dump()
    public_user["email"] = ""
    await hub.send({"type": "user.updated", "user": public_user})
    return user_out(doc, online_ids)


@router.patch("/me/preferences", response_model=UserOut)
async def update_profile_preferences(body: ProfilePreferencesIn, me: dict = Depends(current_user)):
    update = {"name_emoji": body.name_emoji.strip()}
    await db.users.update_one({"user_id": me["user_id"]}, {"$set": update})
    doc = {**me, **update}
    online_ids = await hub.all_online_ids()
    public_user = user_out(doc, online_ids).model_dump()
    public_user["email"] = ""
    await hub.send({"type": "user.updated", "user": public_user})
    return user_out(doc, online_ids)


@router.patch("/me/status", response_model=UserOut)
async def set_status(body: StatusIn, me: dict = Depends(current_user)):
    update = body.model_dump()
    await db.users.update_one({"user_id": me["user_id"]}, {"$set": update})
    doc = {**me, **update}
    online_ids = await hub.all_online_ids()
    public_user = user_out(doc, online_ids).model_dump()
    public_user["email"] = ""
    await hub.send({"type": "user.updated", "user": public_user})
    return user_out(doc, online_ids)


@router.patch("/me/presence", response_model=UserOut)
async def set_presence(body: PresenceStatusIn, me: dict = Depends(current_user)):
    update = body.model_dump()
    await db.users.update_one({"user_id": me["user_id"]}, {"$set": update})
    doc = {**me, **update}
    online_ids = await hub.all_online_ids()
    public_user = user_out(doc, online_ids).model_dump()
    public_user["email"] = ""
    await hub.send({"type": "user.updated", "user": public_user})
    return user_out(doc, online_ids)


@router.get("/users", response_model=List[UserOut])
async def list_users(me: dict = Depends(current_user)):
    docs = await db.users.find({}, {"_id": 0}).sort("name", 1).to_list(1000)
    if not is_admin(me["user_id"]):
        docs = [{**doc, "email": doc.get("email", "") if doc["user_id"] == me["user_id"] else ""} for doc in docs if not doc.get("disabled")]
    online_ids = await hub.all_online_ids()
    return [user_out(d, online_ids) for d in docs]


@router.get("/admin/users", response_model=List[AdminUserOut])
async def list_admin_users(me: dict = Depends(current_user)):
    require_admin(me["user_id"])
    docs = await db.users.find({"bot": {"$ne": True}}, {"_id": 0}).sort("name", 1).to_list(1000)
    env_admins = environment_admin_ids()
    return [AdminUserOut(user_id=d["user_id"], name=d.get("name", "Membro"), handle=d.get("handle", ""), email=d.get("email", ""), is_admin=is_admin(d["user_id"]), disabled=bool(d.get("disabled")), role_managed=d["user_id"] not in env_admins) for d in docs]


@router.patch("/admin/users/{user_id}/role", response_model=AdminUserOut)
async def update_admin_user_role(user_id: str, body: AdminUserRoleUpdate, me: dict = Depends(current_user)):
    require_admin(me["user_id"])
    if user_id == me["user_id"]:
        raise HTTPException(status_code=422, detail="Não é permitido alterar seu próprio papel")
    if user_id in environment_admin_ids():
        raise HTTPException(status_code=422, detail="O papel deste administrador é controlado pela configuração do servidor")
    user = await db.users.find_one({"user_id": user_id}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    if body.role == "admin" and user.get("disabled"):
        raise HTTPException(status_code=422, detail="Restaure o acesso do usuário antes de promovê-lo")
    updated_at = now_iso()
    if body.role == "admin":
        await db.users.update_one({"user_id": user_id}, {"$set": {"role": "admin"}})
    else:
        await db.users.update_one({"user_id": user_id}, {"$unset": {"role": ""}})
    await refresh_dynamic_admin_ids()
    await db.admin_audit.insert_one({"actor_id": me["user_id"], "target_id": user_id, "action": "promoted" if body.role == "admin" else "demoted", "created_at": updated_at})
    if body.role != "admin":
        await hub.close_user(user_id)
    return AdminUserOut(user_id=user_id, name=user.get("name", "Membro"), handle=user.get("handle", ""), email=user.get("email", ""), is_admin=body.role == "admin", disabled=bool(user.get("disabled")), role_managed=True)


@router.patch("/admin/users/{user_id}", response_model=AdminUserOut)
async def update_admin_user_access(user_id: str, body: AdminUserAccessUpdate, me: dict = Depends(current_user)):
    require_admin(me["user_id"])
    if user_id == me["user_id"] or is_admin(user_id):
        raise HTTPException(status_code=422, detail="Não é permitido desativar sua conta ou uma conta administradora")
    user = await db.users.find_one({"user_id": user_id}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    updated_at = now_iso()
    await db.users.update_one({"user_id": user_id}, {"$set": {"disabled": body.disabled, "disabled_at": updated_at if body.disabled else None}})
    await db.admin_audit.insert_one({"actor_id": me["user_id"], "target_id": user_id, "action": "disabled" if body.disabled else "enabled", "created_at": updated_at})
    if body.disabled:
        await hub.close_user(user_id)
    return AdminUserOut(user_id=user_id, name=user.get("name", "Membro"), handle=user.get("handle", ""), email=user.get("email", ""), is_admin=False, disabled=body.disabled)


@router.get("/admin/audit")
async def list_admin_audit(limit: int = Query(100, ge=1, le=500), me: dict = Depends(current_user)):
    require_admin(me["user_id"])
    return await db.admin_audit.find({}, {"_id": 0}).sort("created_at", -1).to_list(limit)


# ---------------------------------------------------------------- channels
async def channel_out(ch: dict, uid: str, reads: dict[str, str]) -> ChannelOut:
    is_member = can_access(ch, uid)
    last = reads.get(ch["id"])
    unread = mentions = 0
    if last is not None or ch.get("is_dm") or uid in ch.get("members", []) or is_admin(uid):
        q = {"channel_id": ch["id"], "parent_id": None, "user_id": {"$ne": uid}}
        if last:
            q["created_at"] = {"$gt": last}
        unread = await db.messages.count_documents(q)
        mentions = await db.messages.count_documents({**q, "mentions": uid})
    response_channel = ch
    if ch.get("is_private") and not ch.get("is_dm") and not is_admin(uid):
        response_channel = {**ch, "members": [ch["created_by"]] if ch.get("created_by") else []}
    return ChannelOut(**response_channel, unread=unread, mentions=mentions, is_member=is_member)


@router.get("/channels", response_model=List[ChannelOut])
async def list_channels(me: dict = Depends(current_user)):
    uid = me["user_id"]
    channel_filter = {} if is_admin(uid) else {
        "$or": [
            {"is_private": {"$ne": True}, "is_dm": {"$ne": True}},
            {"is_private": True, "created_by": uid},
            {"is_dm": True, "members": uid},
        ]
    }
    docs = await db.channels.find(channel_filter, {"_id": 0}).sort("name", 1).to_list(500)
    reads = {r["channel_id"]: r["last_read_at"] for r in await db.reads.find({"user_id": uid}, {"_id": 0}).to_list(1000)}
    return [await channel_out(d, uid, reads) for d in docs]


@router.post("/channels", response_model=ChannelOut)
async def create_channel(body: ChannelCreate, me: dict = Depends(current_user)):
    require_admin(me["user_id"])
    name = re.sub(r"[^a-z0-9\-_à-ú]+", "-", body.name.strip().lower()).strip("-")
    if not name:
        raise HTTPException(status_code=422, detail="Nome inválido")
    if await db.channels.find_one({"name": name, "is_dm": False}):
        raise HTTPException(status_code=409, detail="Já existe um canal com esse nome")
    members = [me["user_id"]] if body.is_private else list({me["user_id"], *body.member_ids})
    ch = {
        "id": str(uuid.uuid4()), "name": name, "topic": body.topic, "is_private": body.is_private,
        "is_dm": False, "is_closed": False, "members": members, "created_by": me["user_id"], "created_at": now_iso(),
    }
    await db.channels.insert_one(dict(ch))
    await broadcast_channel(ch, {"type": "channel.updated", "channel_id": ch["id"]})
    return ChannelOut(**ch)


@router.patch("/channels/{channel_id}", response_model=ChannelOut)
async def update_channel(channel_id: str, body: ChannelUpdate, me: dict = Depends(current_user)):
    require_admin(me["user_id"])
    ch = await get_channel_for(channel_id, me["user_id"])
    changes = body.model_dump(exclude_unset=True)
    for key in ("name", "is_closed"):
        if key in changes and changes[key] is None:
            changes.pop(key)
    if "topic" in changes and changes["topic"] is None:
        changes["topic"] = ""
    if not changes:
        raise HTTPException(status_code=422, detail="Informe ao menos uma alteração")
    if "name" in changes:
        name = re.sub(r"[^a-z0-9\-_à-ú]+", "-", changes["name"].strip().lower()).strip("-")
        if not name:
            raise HTTPException(status_code=422, detail="Nome inválido")
        duplicate = await db.channels.find_one({"name": name, "is_dm": False, "id": {"$ne": channel_id}})
        if duplicate:
            raise HTTPException(status_code=409, detail="Já existe um canal com esse nome")
        changes["name"] = name
    await db.channels.update_one({"id": channel_id}, {"$set": changes})
    ch.update(changes)
    await broadcast_channel(ch, {"type": "channel.updated", "channel_id": channel_id})
    return ChannelOut(**ch)


@router.get("/channels/{channel_id}/canvas")
async def get_channel_canvas(channel_id: str, me: dict = Depends(current_user)):
    await get_channel_for(channel_id, me["user_id"])
    doc = await db.channel_canvas.find_one({"channel_id": channel_id}, {"_id": 0})
    return doc or {"channel_id": channel_id, "content": "", "updated_at": None, "updated_by": None}


@router.put("/channels/{channel_id}/canvas")
async def save_channel_canvas(channel_id: str, body: CanvasUpdate, me: dict = Depends(current_user)):
    channel = await get_channel_for(channel_id, me["user_id"])
    require_channel_open(channel, me["user_id"])
    if channel.get("is_dm"):
        raise HTTPException(status_code=422, detail="Canvas não está disponível em mensagens diretas")
    doc = {"channel_id": channel_id, "content": body.content, "updated_at": now_iso(), "updated_by": me["user_id"]}
    await db.channel_canvas.update_one({"channel_id": channel_id}, {"$set": doc}, upsert=True)
    await broadcast_channel(channel, {"type": "canvas.updated", "channel_id": channel_id}, exclude=me["user_id"])
    return doc


@router.post("/channels/{channel_id}/join", response_model=ChannelOut)
async def join_channel(channel_id: str, me: dict = Depends(current_user)):
    ch = await get_channel_for(channel_id, me["user_id"])
    require_channel_open(ch, me["user_id"])
    await db.channels.update_one({"id": channel_id}, {"$addToSet": {"members": me["user_id"]}})
    ch["members"] = list({*ch.get("members", []), me["user_id"]})
    await broadcast_channel(ch, {"type": "channel.updated", "channel_id": channel_id})
    return ChannelOut(**ch)


@router.post("/channels/{channel_id}/leave", response_model=ChannelOut)
async def leave_channel(channel_id: str, me: dict = Depends(current_user)):
    ch = await get_channel_for(channel_id, me["user_id"])
    if ch.get("is_dm"):
        raise HTTPException(status_code=400, detail="Não é possível sair de uma DM")
    await db.channels.update_one({"id": channel_id}, {"$pull": {"members": me["user_id"]}})
    ch["members"] = [m for m in ch.get("members", []) if m != me["user_id"]]
    await broadcast_channel(ch, {"type": "channel.updated", "channel_id": channel_id})
    await hub.send({"type": "channel.updated", "channel_id": channel_id}, [me["user_id"]])
    return ChannelOut(**ch, is_member=False)


@router.post("/channels/{channel_id}/read")
async def mark_read(channel_id: str, me: dict = Depends(current_user)):
    await get_channel_for(channel_id, me["user_id"])
    await db.reads.update_one(
        {"user_id": me["user_id"], "channel_id": channel_id},
        {"$set": {"last_read_at": now_iso()}}, upsert=True,
    )
    return {"ok": True}


@router.post("/dms", response_model=ChannelOut)
async def open_dm(body: DMCreate, me: dict = Depends(current_user)):
    other = await db.users.find_one({"user_id": body.user_id}, {"_id": 0})
    if not other:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    members = sorted({me["user_id"], body.user_id})
    key = ":".join(members)
    ch = await db.channels.find_one({"dm_key": key}, {"_id": 0})
    if not ch:
        ch = {
            "id": str(uuid.uuid4()), "name": key, "topic": "", "is_private": True, "is_dm": True,
            "members": members, "created_by": me["user_id"], "created_at": now_iso(), "dm_key": key,
        }
        await db.channels.insert_one(dict(ch))
        await broadcast_channel(ch, {"type": "channel.updated", "channel_id": ch["id"]})
    return ChannelOut(**ch)


# ---------------------------------------------------------------- messages
@router.get("/channels/{channel_id}/messages", response_model=List[MessageOut])
async def list_messages(
    channel_id: str,
    before: Optional[str] = Query(None, max_length=40),
    before_id: Optional[str] = Query(None, max_length=80),
    limit: int = Query(50, ge=1, le=100),
    me: dict = Depends(current_user),
):
    await get_channel_for(channel_id, me["user_id"])
    query: dict = {"channel_id": channel_id, "parent_id": None}
    if before:
        if before_id:
            query["$or"] = [
                {"created_at": {"$lt": before}},
                {"created_at": before, "id": {"$lt": before_id}},
            ]
        else:
            query["created_at"] = {"$lt": before}
    docs = await db.messages.find(query, {"_id": 0}).sort([("created_at", -1), ("id", -1)]).to_list(limit)
    return [MessageOut(**d) for d in reversed(docs)]


@router.post("/channels/{channel_id}/messages", response_model=MessageOut)
async def post_message(channel_id: str, body: MessageCreate, me: dict = Depends(current_user)):
    ch = await get_channel_for(channel_id, me["user_id"])
    require_channel_open(ch, me["user_id"])
    text = body.text.strip()
    files: list[dict] = []
    if body.file_ids:
        files = await db.files.find(
            {"id": {"$in": body.file_ids}, "user_id": me["user_id"]},
            {"_id": 0, "id": 1, "name": 1, "content_type": 1, "size": 1},
        ).to_list(20)
    gif = None
    if body.gif:
        if not is_giphy_url(body.gif.url) or (body.gif.preview_url and not is_giphy_url(body.gif.preview_url)):
            raise HTTPException(status_code=422, detail="GIF inválido")
        gif = body.gif.model_dump()
    if not text and not files and not gif:
        raise HTTPException(status_code=422, detail="Mensagem vazia")
    parent = None
    if body.parent_id:
        parent = await db.messages.find_one({"id": body.parent_id, "channel_id": channel_id}, {"_id": 0})
        if not parent or parent.get("parent_id"):
            raise HTTPException(status_code=404, detail="Thread não encontrada")
    if not ch.get("is_dm") and me["user_id"] not in ch.get("members", []):
        await db.channels.update_one({"id": channel_id}, {"$addToSet": {"members": me["user_id"]}})
    msg = {
        "id": str(uuid.uuid4()), "channel_id": channel_id, "user_id": me["user_id"], "text": text,
        "parent_id": body.parent_id, "reply_count": 0, "reply_user_ids": [], "last_reply_at": None,
        "reactions": [], "files": files, "gif": gif, "mentions": await extract_mentions(text),
        "pinned": False, "pinned_by": None, "edited": False, "created_at": now_iso(),
    }
    await db.messages.insert_one(dict(msg))
    await emit_message(ch, "message.new", msg)
    from routers.productivity import notify_message_recipients
    await notify_message_recipients(ch, msg)
    if parent:
        await db.messages.update_one(
            {"id": parent["id"]},
            {"$inc": {"reply_count": 1}, "$addToSet": {"reply_user_ids": me["user_id"]},
             "$set": {"last_reply_at": msg["created_at"]}},
        )
        updated = await db.messages.find_one({"id": parent["id"]}, {"_id": 0})
        if updated:
            await emit_message(ch, "message.updated", updated)
    return MessageOut(**msg)


@router.get("/messages/{message_id}/thread", response_model=ThreadOut)
async def get_thread(
    message_id: str,
    before: Optional[str] = Query(None, max_length=40),
    before_id: Optional[str] = Query(None, max_length=80),
    limit: int = Query(50, ge=1, le=100),
    me: dict = Depends(current_user),
):
    msg, _ = await get_message_for(message_id, me["user_id"])
    query: dict = {"parent_id": message_id}
    if before:
        query["$or"] = [{"created_at": {"$lt": before}}, {"created_at": before, "id": {"$lt": before_id or ""}}]
    replies = await db.messages.find(query, {"_id": 0}).sort([("created_at", -1), ("id", -1)]).to_list(limit + 1)
    has_more = len(replies) > limit
    return ThreadOut(parent=MessageOut(**msg), replies=[MessageOut(**r) for r in reversed(replies[:limit])], has_more=has_more)


@router.patch("/messages/{message_id}", response_model=MessageOut)
async def edit_message(message_id: str, body: MessageEdit, me: dict = Depends(current_user)):
    msg, ch = await get_message_for(message_id, me["user_id"])
    require_channel_open(ch, me["user_id"])
    if msg["user_id"] != me["user_id"]:
        raise HTTPException(status_code=403, detail="Só o autor pode editar")
    update = {"text": body.text.strip(), "edited": True, "mentions": await extract_mentions(body.text)}
    await db.messages.update_one({"id": message_id}, {"$set": update})
    msg.update(update)
    await emit_message(ch, "message.updated", msg)
    return MessageOut(**msg)


@router.delete("/messages/{message_id}")
async def delete_message(message_id: str, me: dict = Depends(current_user)):
    msg, ch = await get_message_for(message_id, me["user_id"])
    require_channel_open(ch, me["user_id"])
    if msg["user_id"] != me["user_id"]:
        raise HTTPException(status_code=403, detail="Só o autor pode excluir")
    await db.messages.delete_one({"id": message_id})
    await db.messages.delete_many({"parent_id": message_id})
    await broadcast_channel(ch, {"type": "message.deleted", "channel_id": ch["id"],
                                 "message_id": message_id, "parent_id": msg.get("parent_id")})
    if msg.get("parent_id"):
        await db.messages.update_one({"id": msg["parent_id"]}, {"$inc": {"reply_count": -1}})
        parent = await db.messages.find_one({"id": msg["parent_id"]}, {"_id": 0})
        if parent:
            await emit_message(ch, "message.updated", parent)
    return {"ok": True}


@router.post("/messages/{message_id}/reactions", response_model=MessageOut)
async def toggle_reaction(message_id: str, body: ReactionIn, me: dict = Depends(current_user)):
    msg, ch = await get_message_for(message_id, me["user_id"])
    require_channel_open(ch, me["user_id"])
    uid = me["user_id"]
    reactions: list[dict] = msg.get("reactions", [])
    found = next((r for r in reactions if r["emoji"] == body.emoji), None)
    if found:
        if uid in found["user_ids"]:
            found["user_ids"].remove(uid)
        else:
            found["user_ids"].append(uid)
    else:
        reactions.append({"emoji": body.emoji, "user_ids": [uid]})
        if body.emoji == "🎫":
            existing_ticket = await db.tickets.find_one({"source_message_id": message_id}, {"_id": 0, "number": 1})
            if not existing_ticket:
                from routers.tickets import create_ticket_from_message
                await create_ticket_from_message(message_id, me)
    reactions = [r for r in reactions if r["user_ids"]]
    await db.messages.update_one({"id": message_id}, {"$set": {"reactions": reactions}})
    msg["reactions"] = reactions
    await emit_message(ch, "message.updated", msg)
    return MessageOut(**msg)


@router.post("/messages/{message_id}/pin", response_model=MessageOut)
async def toggle_pin(message_id: str, me: dict = Depends(current_user)):
    require_admin(me["user_id"])
    msg, ch = await get_message_for(message_id, me["user_id"])
    pinned = not msg.get("pinned", False)
    update = {"pinned": pinned, "pinned_by": me["user_id"] if pinned else None}
    await db.messages.update_one({"id": message_id}, {"$set": update})
    msg.update(update)
    await emit_message(ch, "message.updated", msg)
    return MessageOut(**msg)


@router.get("/channels/{channel_id}/pins", response_model=List[MessageOut])
async def list_pins(channel_id: str, me: dict = Depends(current_user)):
    await get_channel_for(channel_id, me["user_id"])
    docs = await db.messages.find({"channel_id": channel_id, "pinned": True}, {"_id": 0}) \
        .sort("created_at", -1).to_list(100)
    return [MessageOut(**d) for d in docs]


async def accessible_channel_ids(uid: str) -> list[str]:
    channel_filter = {} if is_admin(uid) else {
        "$or": [
            {"is_private": {"$ne": True}, "is_dm": {"$ne": True}},
            {"is_private": True, "created_by": uid},
            {"is_dm": True, "members": uid},
        ]
    }
    docs = await db.channels.find(channel_filter, {"_id": 0, "id": 1}).to_list(1000)
    return [d["id"] for d in docs]


@router.get("/mentions", response_model=List[MessageOut])
async def list_mentions(me: dict = Depends(current_user)):
    ids = await accessible_channel_ids(me["user_id"])
    docs = await db.messages.find({"mentions": me["user_id"], "channel_id": {"$in": ids}}, {"_id": 0}) \
        .sort("created_at", -1).to_list(50)
    return [MessageOut(**d) for d in docs]


@router.get("/search", response_model=SearchOut)
async def search(q: str = Query(min_length=1, max_length=100), me: dict = Depends(current_user)):
    rx = {"$regex": re.escape(q.strip()), "$options": "i"}
    ids = await accessible_channel_ids(me["user_id"])
    msgs = await db.messages.find({"channel_id": {"$in": ids}, "text": rx}, {"_id": 0}) \
        .sort("created_at", -1).to_list(30)
    files = await db.messages.find({"channel_id": {"$in": ids}, "files.name": rx}, {"_id": 0}) \
        .sort("created_at", -1).to_list(10)
    chans = await db.channels.find({"id": {"$in": ids}, "is_dm": False, "name": rx}, {"_id": 0}).to_list(10)
    return SearchOut(
        messages=[MessageOut(**m) for m in msgs],
        channels=[ChannelOut(**c) for c in chans],
        files=[MessageOut(**m) for m in files],
    )


# ---------------------------------------------------------------- files
@router.post("/files", response_model=FileMeta)
async def upload_file(file: UploadFile = File(...), me: dict = Depends(current_user)):
    data = await read_limited_upload(file)
    file_id = str(uuid.uuid4())
    meta = {
        "id": file_id, "name": file.filename or "arquivo",
        "content_type": safe_content_type(data, file.content_type or ""), "size": len(data),
    }
    try:
        storage = await store_file(file_id, data, meta["content_type"])
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        await db.files.insert_one({**meta, **storage, "user_id": me["user_id"], "created_at": now_iso()})
    except Exception:
        await discard_file(storage)
        raise
    return FileMeta(**meta)


@router.get("/files/{file_id}")
async def get_file(file_id: str, download: Optional[int] = None, me: dict = Depends(current_user)):
    # Same-origin Clerk cookies authorize image and download requests from the UI.
    doc = await db.files.find_one({"id": file_id})
    if not doc:
        raise HTTPException(status_code=404, detail="Arquivo não encontrado")
    refs = await db.messages.find({"files.id": file_id}, {"_id": 0, "channel_id": 1}).to_list(100)
    allowed = False
    for ref in refs:
        try:
            await get_channel_for(ref["channel_id"], me["user_id"])
            allowed = True
            break
        except HTTPException:
            continue
    if not refs and doc.get("user_id") == me["user_id"]:
        allowed = True
    if not allowed:
        ticket_refs = await db.ticket_events.find({"files.id": file_id}, {"_id": 0, "ticket_id": 1}).to_list(100)
        for ref in ticket_refs:
            ticket = await db.tickets.find_one({"id": ref["ticket_id"]}, {"_id": 0, "requester_id": 1, "assignee_id": 1})
            if ticket and (is_admin(me["user_id"]) or me["user_id"] in {ticket.get("requester_id"), ticket.get("assignee_id")}):
                allowed = True
                break
    if not allowed:
        raise HTTPException(status_code=404, detail="Arquivo não encontrado")
    try:
        data = await load_file(doc)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    media_type = safe_content_type(data, doc.get("content_type", ""))
    # Only signature-verified images and audio/video containers are rendered inline.
    disp = "inline" if not download and (media_type.startswith("image/") or media_type.startswith(("audio/", "video/"))) else "attachment"
    return Response(
        content=data, media_type=media_type,
        headers={"Content-Disposition": f"{disp}; filename*=UTF-8''{quote(doc['name'])}",
                 "Cache-Control": "private, no-store",
                 "X-Content-Type-Options": "nosniff",
                 "Content-Security-Policy": "sandbox; default-src 'none'"},
    )
