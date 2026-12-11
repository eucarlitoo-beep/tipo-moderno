"""Background delivery for overdue task reminders."""

import asyncio
import logging
from datetime import datetime, timezone

from lib.db import db

logger = logging.getLogger(__name__)


async def reminder_loop() -> None:
    """Notify task owners once when a task becomes overdue."""
    while True:
        try:
            now = datetime.now(timezone.utc).isoformat()
            cursor = db.saved_items.find(
                {"kind": "task", "completed": False, "due_at": {"$type": "string", "$lte": now}, "reminder_sent_at": {"$exists": False}},
                {"_id": 0, "id": 1, "user_id": 1, "title": 1, "due_at": 1},
            ).limit(100)
            async for task in cursor:
                sent_at = datetime.now(timezone.utc).isoformat()
                result = await db.saved_items.update_one(
                    {"id": task["id"], "completed": False, "due_at": task["due_at"], "reminder_sent_at": {"$exists": False}},
                    {"$set": {"reminder_sent_at": sent_at}},
                )
                if result.modified_count:
                    from routers.productivity import create_activity

                    await create_activity(task["user_id"], "reminder", "Tarefa vencida", task.get("title", "Tarefa"))
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Falha ao processar lembretes de tarefas")
        await asyncio.sleep(60)
