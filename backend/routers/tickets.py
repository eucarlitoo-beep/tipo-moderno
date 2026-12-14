"""Chamados de T.I. (tickets) + dashboard stats."""

import re
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo.errors import DuplicateKeyError
from pymongo import ReturnDocument

from lib.auth import current_user
from lib.dates import today_iso
from lib.db import db
from lib.permissions import can_access_channel, configured_admin_ids, is_admin, require_admin, require_channel_open
from models.extras import (
    CountItem, PeriodPoint, TicketCategory, TicketCategoryCreate, TicketCommentCreate, TicketCreate, TicketEventOut, TicketOut,
    TicketStats, TicketUpdate,
)

router = APIRouter(prefix="/tickets", tags=["tickets"])

PRIORITIES = [
    ("urgente", "Urgente", "#F43F5E"),
    ("alta", "Alta", "#F59E0B"),
    ("media", "Média", "#00E5FF"),
    ("baixa", "Baixa", "#34D399"),
]
PALETTE = ["#00E5FF", "#3B82F6", "#A78BFA", "#34D399", "#F59E0B", "#F472B6", "#22D3EE", "#F43F5E", "#84CC16", "#94A3B8"]
DEFAULT_CATEGORIES = [
    "Computador / Hardware", "Software / Programas", "Rede e Internet", "Impressora",
    "Acesso e Senhas", "Projetor / Audiovisual", "Sistema acadêmico", "Outros",
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _ticket_event(ticket_id: str, actor_id: str, kind: str, text: str = "", files: Optional[list[dict]] = None) -> dict:
    event = {"id": str(uuid.uuid4()), "ticket_id": ticket_id, "actor_id": actor_id,
             "kind": kind, "text": text[:4000], "files": files or [], "created_at": now_iso()}
    await db.ticket_events.insert_one(dict(event))
    return event


async def _accessible_ticket(ticket_id: str, user_id: str) -> dict:
    ticket = await db.tickets.find_one({"id": ticket_id}, {"_id": 0})
    if not ticket or (not is_admin(user_id) and user_id not in {ticket.get("requester_id"), ticket.get("assignee_id")}):
        raise HTTPException(status_code=404, detail="Chamado não encontrado")
    return ticket


def _zone(tz: Optional[str]) -> ZoneInfo:
    try:
        return ZoneInfo(tz or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(status_code=422, detail="Fuso horário inválido")


async def _categories() -> list[dict]:
    cats = await db.ticket_categories.find({}, {"_id": 0}).sort("order", 1).to_list(200)
    if cats:
        return cats
    # first run: register the default school-IT categories (configuration, not ticket data)
    docs = [
        {"id": str(uuid.uuid4()), "name": n, "color": PALETTE[i % len(PALETTE)], "order": i}
        for i, n in enumerate(DEFAULT_CATEGORIES)
    ]
    await db.ticket_categories.insert_many([dict(d) for d in docs])
    return docs


@router.get("/categories", response_model=List[TicketCategory])
async def list_categories(_me: dict = Depends(current_user)):
    return [TicketCategory(**c) for c in await _categories()]


@router.post("/categories", response_model=TicketCategory)
async def create_category(body: TicketCategoryCreate, me: dict = Depends(current_user)):
    require_admin(me["user_id"])
    cats = await _categories()
    name = body.name.strip()
    if any(c["name"].lower() == name.lower() for c in cats):
        raise HTTPException(status_code=409, detail="Categoria já existe")
    doc = {"id": str(uuid.uuid4()), "name": name, "color": PALETTE[len(cats) % len(PALETTE)], "order": len(cats)}
    await db.ticket_categories.insert_one(dict(doc))
    return TicketCategory(**doc)


@router.get("", response_model=List[TicketOut])
async def list_tickets(
    status: Optional[str] = Query(None, pattern="^(aberto|em_atendimento|resolvido)$"),
    q: Optional[str] = Query(None, max_length=80),
    _me: dict = Depends(current_user),
):
    filt: dict = {}
    if status:
        filt["status"] = status
    if q and q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        filt["$or"] = [{"title": rx}, {"description": rx}, {"location": rx}]
    if not is_admin(_me["user_id"]):
        owner_filter = {"$or": [{"requester_id": _me["user_id"]}, {"assignee_id": _me["user_id"]}]}
        if "$or" in filt:
            filt["$and"] = [owner_filter, {"$or": filt.pop("$or")}]
        else:
            filt.update(owner_filter)
    docs = await db.tickets.find(filt, {"_id": 0}).sort("created_at", -1).to_list(500)
    return [TicketOut(**d) for d in docs]


@router.post("", response_model=TicketOut)
async def create_ticket(body: TicketCreate, me: dict = Depends(current_user)):
    if not await db.ticket_categories.find_one({"id": body.category_id}):
        raise HTTPException(status_code=422, detail="Categoria inválida")
    counter = await db.counters.find_one_and_update(
        {"_id": "tickets"}, {"$inc": {"seq": 1}}, upsert=True, return_document=ReturnDocument.AFTER,
    )
    ts = now_iso()
    doc = {
        "id": str(uuid.uuid4()), "number": counter["seq"], "title": body.title.strip(),
        "description": body.description.strip(), "category_id": body.category_id,
        "priority": body.priority, "status": "aberto", "location": body.location.strip(),
        "requester_id": me["user_id"], "assignee_id": None,
        "created_at": ts, "updated_at": ts, "resolved_at": None,
    }
    await db.tickets.insert_one(dict(doc))
    await _ticket_event(doc["id"], me["user_id"], "created", "Chamado aberto")
    from routers.productivity import create_activity
    for admin_id in configured_admin_ids() - {me["user_id"]}:
        await create_activity(admin_id, "ticket", f"Novo chamado #{doc['number']}", doc["title"],
                              actor_id=me["user_id"], ticket_id=doc["id"])
    return TicketOut(**doc)


@router.post("/from-message", response_model=TicketOut)
async def create_ticket_from_message(message_id: str = Query(min_length=1), me: dict = Depends(current_user)):
    message = await db.messages.find_one({"id": message_id}, {"_id": 0})
    if not message:
        raise HTTPException(status_code=404, detail="Mensagem não encontrada")
    channel = await db.channels.find_one({"id": message["channel_id"]}, {"_id": 0})
    if not channel or not can_access_channel(channel, me["user_id"]):
        raise HTTPException(status_code=404, detail="Mensagem não encontrada")
    require_channel_open(channel, me["user_id"])
    existing_ticket = await db.tickets.find_one({"source_message_id": message_id}, {"_id": 0})
    if existing_ticket:
        if existing_ticket.get("requester_id") != me["user_id"] and not is_admin(me["user_id"]):
            raise HTTPException(status_code=409, detail="Esta mensagem já gerou um chamado")
        return TicketOut(**existing_ticket)
    categories = await _categories()
    counter = await db.counters.find_one_and_update(
        {"_id": "tickets"}, {"$inc": {"seq": 1}}, upsert=True, return_document=ReturnDocument.AFTER,
    )
    source_text = message.get("text", "").strip() or "Chamado aberto a partir de um arquivo compartilhado."
    title = source_text.splitlines()[0][:140] or "Chamado criado a partir de uma mensagem"
    ts = now_iso()
    doc = {
        "id": str(uuid.uuid4()), "number": counter["seq"], "title": title, "description": source_text[:4000],
        "category_id": categories[-1]["id"], "priority": "media", "status": "aberto", "location": "",
        "requester_id": me["user_id"], "assignee_id": None, "source_message_id": message_id,
        "created_at": ts, "updated_at": ts, "resolved_at": None,
    }
    try:
        await db.tickets.insert_one(dict(doc))
    except DuplicateKeyError:
        # The unique partial index makes concurrent requests for one source message idempotent.
        existing_ticket = await db.tickets.find_one({"source_message_id": message_id}, {"_id": 0})
        if not existing_ticket:
            raise
        if existing_ticket.get("requester_id") != me["user_id"] and not is_admin(me["user_id"]):
            raise HTTPException(status_code=409, detail="Esta mensagem já gerou um chamado")
        return TicketOut(**existing_ticket)
    await _ticket_event(doc["id"], me["user_id"], "created", "Chamado criado a partir de uma mensagem")
    from routers.productivity import create_activity
    for admin_id in configured_admin_ids() - {me["user_id"]}:
        await create_activity(admin_id, "ticket", f"Chamado #{doc['number']} criado pela conversa", title,
                              actor_id=me["user_id"], ticket_id=doc["id"], channel_id=channel["id"], message_id=message_id)
    return TicketOut(**doc)


@router.get("/{ticket_id}/events", response_model=List[TicketEventOut])
async def list_ticket_events(ticket_id: str, me: dict = Depends(current_user)):
    await _accessible_ticket(ticket_id, me["user_id"])
    docs = await db.ticket_events.find({"ticket_id": ticket_id}, {"_id": 0}).sort("created_at", 1).to_list(500)
    return [TicketEventOut(**doc) for doc in docs]


@router.post("/{ticket_id}/comments", response_model=TicketEventOut)
async def comment_ticket(ticket_id: str, body: TicketCommentCreate, me: dict = Depends(current_user)):
    ticket = await _accessible_ticket(ticket_id, me["user_id"])
    text = body.text.strip()
    if not text and not body.file_ids:
        raise HTTPException(status_code=422, detail="Escreva uma mensagem ou anexe um arquivo")
    if len(set(body.file_ids)) != len(body.file_ids):
        raise HTTPException(status_code=422, detail="Arquivo repetido")
    files = []
    for file_id in body.file_ids:
        file_doc = await db.files.find_one({"id": file_id, "user_id": me["user_id"]}, {"_id": 0, "id": 1, "name": 1, "content_type": 1, "size": 1})
        if not file_doc:
            raise HTTPException(status_code=404, detail="Arquivo não encontrado")
        files.append(file_doc)
    event = await _ticket_event(ticket_id, me["user_id"], "comment", text, files)
    from routers.productivity import create_activity

    recipients = {ticket["requester_id"], ticket.get("assignee_id")} - {None, me["user_id"]}
    for recipient in recipients:
        await create_activity(recipient, "ticket", f"Nova resposta no chamado #{ticket['number']}", text[:180] or "Compartilhou um anexo",
                              actor_id=me["user_id"], ticket_id=ticket_id, message_id=ticket.get("source_message_id"))
    return TicketEventOut(**event)


@router.patch("/{ticket_id}", response_model=TicketOut)
async def update_ticket(ticket_id: str, body: TicketUpdate, me: dict = Depends(current_user)):
    require_admin(me["user_id"])
    ticket = await db.tickets.find_one({"id": ticket_id}, {"_id": 0})
    if not ticket:
        raise HTTPException(status_code=404, detail="Chamado não encontrado")
    changes = body.model_dump(exclude_unset=True)
    if "category_id" in changes and not await db.ticket_categories.find_one({"id": changes["category_id"]}):
        raise HTTPException(status_code=422, detail="Categoria inválida")
    if "assignee_id" in changes and changes["assignee_id"] and not await db.users.find_one({"user_id": changes["assignee_id"], "disabled": {"$ne": True}}):
        raise HTTPException(status_code=422, detail="Responsável inválido")
    if "status" in changes:
        changes["resolved_at"] = now_iso() if changes["status"] == "resolvido" else None
    changes["updated_at"] = now_iso()
    doc = await db.tickets.find_one_and_update(
        {"id": ticket_id}, {"$set": changes}, projection={"_id": 0}, return_document=ReturnDocument.AFTER,
    )
    for key, kind in (("status", "status"), ("assignee_id", "assignment"), ("priority", "priority")):
        if key in changes and changes.get(key) != ticket.get(key):
            await _ticket_event(ticket_id, me["user_id"], kind, f"{key}: {ticket.get(key)} → {changes.get(key)}")
    if any(key in changes for key in ("status", "assignee_id")):
        from routers.productivity import create_activity
        recipients = {ticket["requester_id"]}
        if ticket.get("assignee_id"):
            recipients.add(ticket["assignee_id"])
        if doc.get("assignee_id"):
            recipients.add(doc["assignee_id"])
        summary = f"Chamado #{doc['number']} atualizado: {doc['status']}"
        for recipient in recipients - {me["user_id"]}:
            await create_activity(recipient, "ticket", summary, doc["title"], actor_id=me["user_id"],
                                  ticket_id=doc["id"], message_id=doc.get("source_message_id"))
    return TicketOut(**doc)


@router.get("/stats", response_model=TicketStats)
async def ticket_stats(
    tz: Optional[str] = Query(None, max_length=64),
    start: Optional[date] = None,
    end: Optional[date] = None,
    me: dict = Depends(current_user),
):
    scope = {} if is_admin(me["user_id"]) else {"requester_id": me["user_id"]}
    zone = _zone(tz)
    end_d = end or date.fromisoformat(today_iso(zone.key))
    start_d = start or end_d - timedelta(days=29)
    if start_d > end_d:
        raise HTTPException(status_code=422, detail="Data inicial maior que a final")
    if (end_d - start_d).days > 366:
        raise HTTPException(status_code=422, detail="Período máximo de 1 ano")

    lo = datetime.combine(start_d, time.min, zone).astimezone(timezone.utc).isoformat()
    hi = datetime.combine(end_d + timedelta(days=1), time.min, zone).astimezone(timezone.utc).isoformat()
    def day_group(field: str) -> dict:
        return {"$dateToString": {
            "format": "%Y-%m-%d",
            "date": {"$dateFromString": {"dateString": f"${field}"}},
            "timezone": zone.key,
        }}

    created_result = (await db.tickets.aggregate([
        {"$match": {**scope, "created_at": {"$gte": lo, "$lt": hi}}},
        {"$facet": {
            "days": [{"$group": {"_id": day_group("created_at"), "count": {"$sum": 1}}}],
            "priority": [{"$group": {"_id": "$priority", "count": {"$sum": 1}}}],
            "category": [{"$group": {"_id": "$category_id", "count": {"$sum": 1}}}],
        }},
    ]).to_list(1))[0]
    resolved_days = await db.tickets.aggregate([
        {"$match": {**scope, "resolved_at": {"$gte": lo, "$lt": hi}}},
        {"$group": {"_id": day_group("resolved_at"), "count": {"$sum": 1}}},
    ]).to_list(367)

    days = [(start_d + timedelta(days=i)).isoformat() for i in range((end_d - start_d).days + 1)]
    opened_by_day = {d: 0 for d in days}
    resolved_by_day = {d: 0 for d in days}
    for row in created_result["days"]:
        opened_by_day[row["_id"]] = row["count"]
    for row in resolved_days:
        resolved_by_day[row["_id"]] = row["count"]

    pr_counts = {row["_id"]: row["count"] for row in created_result["priority"]}
    cat_counts = {row["_id"]: row["count"] for row in created_result["category"]}
    total_created = sum(row["count"] for row in created_result["days"])
    total_resolved = sum(row["count"] for row in resolved_days)
    cats = await _categories()

    return TicketStats(
        start=start_d.isoformat(), end=end_d.isoformat(), total=total_created,
        open_now=await db.tickets.count_documents({**scope, "status": "aberto"}),
        in_progress_now=await db.tickets.count_documents({**scope, "status": "em_atendimento"}),
        resolved_in_period=total_resolved,
        period=[PeriodPoint(date=d, abertos=opened_by_day[d], resolvidos=resolved_by_day[d]) for d in days],
        priority=[CountItem(key=k, label=label, count=pr_counts.get(k, 0), color=color) for k, label, color in PRIORITIES],
        category=sorted(
            [CountItem(key=c["id"], label=c["name"], count=cat_counts.get(c["id"], 0), color=c["color"]) for c in cats],
            key=lambda x: -x.count,
        ),
    )
