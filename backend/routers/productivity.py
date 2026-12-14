"""Saved messages, personal tasks, activity feed, and per-channel notification controls."""

import uuid
import json
import logging
import os
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from starlette.concurrency import run_in_threadpool

from lib.auth import current_user
from lib.db import db
from lib.permissions import can_access_channel, is_admin
from lib.realtime import hub
from models.extras import ActivityOut, NotificationPreferenceIn, PushSubscriptionIn, SavedItemCreate, SavedItemOut, SavedItemUpdate

router = APIRouter(tags=["productivity"])
logger = logging.getLogger(__name__)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def push_enabled() -> bool:
    key_path = os.getenv("VAPID_PRIVATE_KEY_PATH", "").strip()
    return bool(os.getenv("VAPID_PUBLIC_KEY", "").strip() and key_path and os.path.isfile(key_path))


async def _accessible_message(message_id: str, user_id: str) -> tuple[dict, dict]:
    message = await db.messages.find_one({"id": message_id}, {"_id": 0})
    if not message:
        raise HTTPException(status_code=404, detail="Mensagem não encontrada")
    channel = await db.channels.find_one({"id": message["channel_id"]}, {"_id": 0})
    if not channel or not can_access_channel(channel, user_id):
        raise HTTPException(status_code=404, detail="Mensagem não encontrada")
    return message, channel


async def create_activity(user_id: str, kind: str, title: str, body: str = "", **refs) -> dict:
    item = {
        "id": str(uuid.uuid4()), "user_id": user_id, "kind": kind, "title": title[:160],
        "body": body[:500], "actor_id": refs.get("actor_id", ""), "channel_id": refs.get("channel_id"),
        "message_id": refs.get("message_id"), "ticket_id": refs.get("ticket_id"), "read": False,
        "created_at": now_iso(),
    }
    await db.activity.insert_one(dict(item))
    await hub.send({"type": "activity.new", "activity": ActivityOut(**item).model_dump()}, [user_id])
    await _send_push(user_id, item)
    return item


def _push_one(subscription: dict, payload: dict) -> int | None:
    from pywebpush import WebPushException, webpush

    try:
        webpush(
            subscription_info=subscription,
            data=json.dumps(payload, ensure_ascii=False),
            vapid_private_key=os.environ["VAPID_PRIVATE_KEY_PATH"],
            vapid_claims={"sub": os.getenv("VAPID_SUBJECT", "mailto:admin@example.com")},
            ttl=86400,
            timeout=10,
        )
        return None
    except WebPushException as exc:
        response = getattr(exc, "response", None)
        return getattr(response, "status_code", None)


async def _send_push(user_id: str, item: dict) -> None:
    if not push_enabled():
        return
    subscriptions = await db.push_subscriptions.find({"user_id": user_id}, {"_id": 0}).to_list(100)
    payload = {
        "title": item["title"],
        "body": item.get("body", "")[:240],
        "url": f"/app/{item['channel_id']}" if item.get("channel_id") else ("/app/tickets" if item.get("ticket_id") else "/app/activity"),
        "tag": item["id"],
    }
    for saved in subscriptions:
        subscription = saved.get("subscription", {})
        try:
            status = await run_in_threadpool(_push_one, subscription, payload)
            if status in {404, 410}:
                await db.push_subscriptions.delete_one({"user_id": user_id, "endpoint": saved["endpoint"]})
        except Exception:
            logger.exception("Falha ao enviar notificação push para um dispositivo")


@router.get("/notifications/push/config")
async def get_push_config(me: dict = Depends(current_user)):
    public_key = os.getenv("VAPID_PUBLIC_KEY", "").strip()
    return {"enabled": push_enabled(), "public_key": public_key if push_enabled() else ""}


@router.post("/notifications/push/subscribe")
async def subscribe_push(body: PushSubscriptionIn, me: dict = Depends(current_user)):
    if not push_enabled():
        raise HTTPException(status_code=503, detail="Notificações push ainda não foram configuradas no servidor")
    endpoint = str(body.endpoint)
    subscription = body.model_dump(mode="json")
    # A browser endpoint belongs to one signed-in account at a time on shared devices.
    await db.push_subscriptions.delete_many({"endpoint": endpoint, "user_id": {"$ne": me["user_id"]}})
    await db.push_subscriptions.update_one(
        {"user_id": me["user_id"], "endpoint": endpoint},
        {"$set": {"subscription": subscription, "updated_at": now_iso()}},
        upsert=True,
    )
    return {"ok": True}


@router.post("/notifications/push/unsubscribe")
async def unsubscribe_push(body: PushSubscriptionIn, me: dict = Depends(current_user)):
    await db.push_subscriptions.delete_one({"user_id": me["user_id"], "endpoint": str(body.endpoint)})
    return {"ok": True}


async def notify_message_recipients(channel: dict, message: dict) -> None:
    """Persist mentions, DM and thread notifications while respecting channel preferences."""
    author_id = message["user_id"]
    mentions = set(message.get("mentions", [])) - {author_id}
    recipients = set(mentions)
    kind_by_user = {uid: "mention" for uid in mentions}
    if channel.get("is_dm"):
        for uid in channel.get("members", []):
            if uid != author_id:
                recipients.add(uid)
                kind_by_user.setdefault(uid, "dm")
    if message.get("parent_id"):
        parent = await db.messages.find_one({"id": message["parent_id"]}, {"_id": 0, "user_id": 1, "reply_user_ids": 1})
        if parent:
            thread_people = set(parent.get("reply_user_ids", [])) | {parent.get("user_id", "")}
            for uid in thread_people - {author_id}:
                recipients.add(uid)
                kind_by_user.setdefault(uid, "reply")

    recipients = {uid for uid in recipients if can_access_channel(channel, uid)}

    if not recipients:
        return
    prefs = await db.notification_preferences.find(
        {"user_id": {"$in": list(recipients)}, "channel_id": channel["id"]}, {"_id": 0}
    ).to_list(len(recipients))
    modes = {p["user_id"]: p["mode"] for p in prefs}
    author = await db.users.find_one({"user_id": author_id}, {"_id": 0, "name": 1})
    author_name = author.get("name", "Alguém") if author else "Alguém"
    snippet = (message.get("text") or "Compartilhou um arquivo")[:180]
    for uid in recipients:
        mode = modes.get(uid, "all")
        if mode == "muted" or (mode == "mentions" and uid not in mentions):
            continue
        kind = kind_by_user.get(uid, "mention")
        await create_activity(
            uid, kind, f"{author_name} mencionou você" if kind == "mention" else f"Nova atividade de {author_name}",
            snippet, actor_id=author_id, channel_id=channel["id"], message_id=message["id"],
        )


@router.get("/saved", response_model=list[SavedItemOut])
async def list_saved_items(
    kind: Optional[Literal["saved", "task"]] = None,
    completed: Optional[bool] = None,
    me: dict = Depends(current_user),
):
    query: dict = {"user_id": me["user_id"]}
    if kind:
        query["kind"] = kind
    if completed is not None:
        query["completed"] = completed
    docs = await db.saved_items.find(query, {"_id": 0}).sort("updated_at", -1).to_list(500)
    if not is_admin(me["user_id"]):
        visible = []
        for item in docs:
            channel_id = item.get("channel_id")
            if channel_id:
                channel = await db.channels.find_one({"id": channel_id}, {"_id": 0})
                if not channel or not can_access_channel(channel, me["user_id"]):
                    continue
            visible.append(item)
        docs = visible
    return [SavedItemOut(**doc) for doc in docs]


@router.post("/saved", response_model=SavedItemOut)
async def save_item(body: SavedItemCreate, me: dict = Depends(current_user)):
    if bool(body.message_id) == bool(body.file_id):
        raise HTTPException(status_code=422, detail="Informe uma mensagem ou um arquivo para salvar")
    user_id = me["user_id"]
    query: dict = {"user_id": user_id, "message_id": body.message_id} if body.message_id else {"user_id": user_id, "file_id": body.file_id}
    channel_id = None
    source_message_id = None
    if body.message_id:
        message, channel = await _accessible_message(body.message_id, user_id)
        channel_id = channel["id"]
        default_title = (message.get("text") or "Mensagem salva").strip()[:160]
    else:
        file_doc = await db.files.find_one({"id": body.file_id}, {"_id": 0, "id": 1, "name": 1, "user_id": 1})
        if not file_doc:
            raise HTTPException(status_code=404, detail="Arquivo não encontrado")
        refs = await db.messages.find({"files.id": body.file_id}, {"_id": 0, "id": 1, "channel_id": 1}).to_list(100)
        accessible = False
        for ref in refs:
            try:
                await _accessible_message(ref["id"], user_id)
                channel_id = ref["channel_id"]
                source_message_id = ref["id"]
                accessible = True
                break
            except (HTTPException, KeyError):
                continue
        if not refs and file_doc.get("user_id") == user_id:
            accessible = True
        if not accessible:
            raise HTTPException(status_code=404, detail="Arquivo não encontrado")
        default_title = file_doc.get("name", "Arquivo salvo")

    existing = await db.saved_items.find_one(query, {"_id": 0})
    if existing:
        reminder_changed = body.due_at != existing.get("due_at") or body.kind != existing.get("kind")
        existing.update({"kind": body.kind, "title": body.title.strip() or existing.get("title") or default_title,
                         "note": body.note, "due_at": body.due_at, "updated_at": now_iso()})
        update = {"$set": existing}
        if reminder_changed:
            existing.pop("reminder_sent_at", None)
            update["$set"].pop("reminder_sent_at", None)
            update["$unset"] = {"reminder_sent_at": ""}
        await db.saved_items.update_one({"id": existing["id"]}, update)
        return SavedItemOut(**existing)
    doc = {
        "id": str(uuid.uuid4()), "user_id": user_id, "kind": body.kind,
        **({"message_id": body.message_id} if body.message_id else {"file_id": body.file_id}),
        **({"source_message_id": source_message_id} if source_message_id else {}),
        "channel_id": channel_id, "title": body.title.strip() or default_title, "note": body.note,
        "due_at": body.due_at, "completed": False, "created_at": now_iso(), "updated_at": now_iso(),
    }
    await db.saved_items.insert_one(dict(doc))
    return SavedItemOut(**doc)


@router.patch("/saved/{item_id}", response_model=SavedItemOut)
async def update_saved_item(item_id: str, body: SavedItemUpdate, me: dict = Depends(current_user)):
    item = await db.saved_items.find_one({"id": item_id, "user_id": me["user_id"]}, {"_id": 0})
    if not item:
        raise HTTPException(status_code=404, detail="Item não encontrado")
    changes = body.model_dump(exclude_unset=True)
    reminder_changed = "due_at" in changes or "kind" in changes
    if changes.get("due_at") == "":
        changes["due_at"] = None
    if "completed" in changes:
        changes["completed_at"] = now_iso() if changes["completed"] else None
    changes["updated_at"] = now_iso()
    item.update(changes)
    update = {"$set": changes}
    if reminder_changed:
        update["$unset"] = {"reminder_sent_at": ""}
    await db.saved_items.update_one({"id": item_id, "user_id": me["user_id"]}, update)
    return SavedItemOut(**item)


@router.delete("/saved/{item_id}")
async def delete_saved_item(item_id: str, me: dict = Depends(current_user)):
    result = await db.saved_items.delete_one({"id": item_id, "user_id": me["user_id"]})
    if not result.deleted_count:
        raise HTTPException(status_code=404, detail="Item não encontrado")
    return {"ok": True}


@router.get("/activity", response_model=list[ActivityOut])
async def list_activity(
    filter: Literal["all", "unread", "mentions", "dms", "replies", "tickets"] = Query("all"),
    me: dict = Depends(current_user),
):
    query: dict = {"user_id": me["user_id"]}
    if filter == "unread":
        query["read"] = False
    elif filter != "all":
        query["kind"] = {"mentions": "mention", "dms": "dm", "replies": "reply", "tickets": "ticket"}[filter]
    docs = await db.activity.find(query, {"_id": 0}).sort("created_at", -1).to_list(200)
    if not is_admin(me["user_id"]):
        visible = []
        for item in docs:
            if item.get("channel_id"):
                channel = await db.channels.find_one({"id": item["channel_id"]}, {"_id": 0})
                if not channel or not can_access_channel(channel, me["user_id"]):
                    continue
            visible.append(item)
        docs = visible
    return [ActivityOut(**doc) for doc in docs]


@router.patch("/activity/{activity_id}")
async def mark_activity_read(activity_id: str, me: dict = Depends(current_user)):
    result = await db.activity.update_one({"id": activity_id, "user_id": me["user_id"]}, {"$set": {"read": True}})
    if not result.matched_count:
        raise HTTPException(status_code=404, detail="Notificação não encontrada")
    return {"ok": True}


@router.post("/activity/read")
async def mark_all_activity_read(me: dict = Depends(current_user)):
    await db.activity.update_many({"user_id": me["user_id"], "read": False}, {"$set": {"read": True}})
    return {"ok": True}


@router.get("/notifications/preferences")
async def list_notification_preferences(me: dict = Depends(current_user)):
    return await db.notification_preferences.find({"user_id": me["user_id"]}, {"_id": 0, "channel_id": 1, "mode": 1}).to_list(500)


@router.put("/notifications/preferences")
async def set_notification_preference(body: NotificationPreferenceIn, me: dict = Depends(current_user)):
    await _accessible_channel(body.channel_id, me["user_id"])
    await db.notification_preferences.update_one(
        {"user_id": me["user_id"], "channel_id": body.channel_id},
        {"$set": {"mode": body.mode}}, upsert=True,
    )
    return {"channel_id": body.channel_id, "mode": body.mode}


async def _accessible_channel(channel_id: str, user_id: str) -> dict:
    channel = await db.channels.find_one({"id": channel_id}, {"_id": 0})
    if not channel or not can_access_channel(channel, user_id):
        raise HTTPException(status_code=404, detail="Canal não encontrado")
    return channel
