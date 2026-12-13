"""Shared Mongo handle — import `client`/`db` from here (server.py, routers, seed.py)."""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ASCENDING, DESCENDING, IndexModel

load_dotenv(Path(__file__).parent.parent / ".env")

mongo_url = os.environ["MONGO_URL"]
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ["DB_NAME"]]

logger = logging.getLogger(__name__)

# One entry per collection: every field a route filters, sorts, or dedupes on. Applied by ensure_indexes() at startup.
INDEXES: dict[str, list[IndexModel]] = {
    "status_checks": [IndexModel([("timestamp", DESCENDING)], name="timestamp_desc")],
    "users": [
        IndexModel([("user_id", ASCENDING)], name="user_id", unique=True),
        IndexModel([("handle", ASCENDING)], name="handle"),
    ],
    "channels": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("members", ASCENDING)], name="members"),
        IndexModel([("dm_key", ASCENDING)], name="dm_key", sparse=True),
    ],
    "channel_canvas": [IndexModel([("channel_id", ASCENDING)], name="canvas_channel", unique=True)],
    "admin_audit": [IndexModel([("created_at", DESCENDING)], name="admin_audit_created")],
    "messages": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("channel_id", ASCENDING), ("parent_id", ASCENDING), ("created_at", DESCENDING), ("id", DESCENDING)], name="channel_parent_created_id"),
        IndexModel([("parent_id", ASCENDING), ("created_at", ASCENDING)], name="parent_created"),
        IndexModel([("mentions", ASCENDING), ("created_at", DESCENDING)], name="mentions_created"),
    ],
    "reads": [IndexModel([("user_id", ASCENDING), ("channel_id", ASCENDING)], name="user_channel", unique=True)],
    "files": [IndexModel([("id", ASCENDING)], name="id", unique=True)],
    "news_translations": [IndexModel([("id", ASCENDING)], name="id", unique=True)],
    "news_articles": [IndexModel([("id", ASCENDING)], name="id", unique=True)],
    "saved_news": [IndexModel([("user_id", ASCENDING), ("item.id", ASCENDING)], name="user_saved_news", unique=True)],
    "ai_messages": [IndexModel([("user_id", ASCENDING), ("channel_id", ASCENDING), ("created_at", ASCENDING)], name="user_channel_created")],
    "saved_items": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("user_id", ASCENDING), ("kind", ASCENDING), ("completed", ASCENDING), ("updated_at", DESCENDING)], name="saved_user_kind_updated"),
        IndexModel([("user_id", ASCENDING), ("message_id", ASCENDING)], name="saved_user_message", unique=True, partialFilterExpression={"message_id": {"$type": "string"}}),
        IndexModel([("user_id", ASCENDING), ("file_id", ASCENDING)], name="saved_user_file", unique=True, partialFilterExpression={"file_id": {"$type": "string"}}),
        IndexModel([("kind", ASCENDING), ("completed", ASCENDING), ("due_at", ASCENDING)], name="task_due_lookup"),
    ],
    "activity": [
        IndexModel([("id", ASCENDING)], name="id", unique=True),
        IndexModel([("user_id", ASCENDING), ("read", ASCENDING), ("created_at", DESCENDING)], name="activity_user_read_created"),
    ],
    "notification_preferences": [IndexModel([("user_id", ASCENDING), ("channel_id", ASCENDING)], name="notification_user_channel", unique=True)],
    "push_subscriptions": [IndexModel([("user_id", ASCENDING), ("endpoint", ASCENDING)], name="push_user_endpoint", unique=True)],
    "tickets": [
        IndexModel([("id", ASCENDING)], name="ticket_id", unique=True),
        IndexModel([("number", ASCENDING)], name="ticket_number", unique=True),
        IndexModel(
            [("source_message_id", ASCENDING)], name="ticket_source_message", unique=True,
            partialFilterExpression={"source_message_id": {"$type": "string"}},
        ),
        IndexModel([("created_at", ASCENDING)], name="ticket_created_at"),
        IndexModel([("resolved_at", ASCENDING)], name="ticket_resolved_at"),
        IndexModel([("requester_id", ASCENDING), ("created_at", DESCENDING)], name="ticket_requester_created"),
        IndexModel([("requester_id", ASCENDING), ("resolved_at", ASCENDING)], name="ticket_requester_resolved"),
        IndexModel([("assignee_id", ASCENDING), ("created_at", DESCENDING)], name="ticket_assignee_created"),
    ],
    "ticket_events": [IndexModel([("ticket_id", ASCENDING), ("created_at", ASCENDING)], name="ticket_events_created")],
    "google_connections": [IndexModel([("user_id", ASCENDING)], name="google_user", unique=True)],
    "integration_oauth_states": [
        IndexModel([("state", ASCENDING)], name="oauth_state", unique=True),
        IndexModel([("expires_at", ASCENDING)], name="oauth_state_expiry", expireAfterSeconds=0),
    ],
    "ws_tickets": [
        IndexModel([("ticket_hash", ASCENDING)], name="ws_ticket_hash", unique=True),
        IndexModel([("expires_at", ASCENDING)], name="ws_ticket_expiry", expireAfterSeconds=0),
    ],
}


async def ensure_indexes() -> None:
    critical_errors = []
    for collection, models in INDEXES.items():
        for model in models:  # one at a time so a bad spec skips only itself
            try:
                await db[collection].create_indexes([model])
            except Exception as exc:
                logger.error("ensure_indexes(%s.%s): %s", collection, model.document["name"], exc)
                if collection == "tickets" and model.document["name"] in {
                    "ticket_id", "ticket_number", "ticket_source_message",
                }:
                    critical_errors.append(model.document["name"])
    if critical_errors:
        raise RuntimeError(
            "Índices únicos de chamados não foram criados: " + ", ".join(critical_errors)
            + ". Corrija duplicatas existentes antes de iniciar a API."
        )
