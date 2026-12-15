import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, APIRouter, HTTPException
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
import os
import logging
from pathlib import Path
from lib.config import configured_cors_origins


ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
from lib.db import client, ensure_indexes


# Startup runs before the yield, shutdown after it. Add your own setup/teardown here.
@asynccontextmanager
async def lifespan(app: FastAPI):
    await client.admin.command("ping")
    await ensure_indexes()
    from lib.reminders import reminder_loop
    from lib.permissions import dynamic_admin_sync_loop
    from lib.realtime import hub

    app.state.reminder_task = asyncio.create_task(reminder_loop())
    app.state.admin_role_sync_task = asyncio.create_task(dynamic_admin_sync_loop())
    await hub.start()
    yield
    app.state.reminder_task.cancel()
    app.state.admin_role_sync_task.cancel()
    await asyncio.gather(app.state.reminder_task, app.state.admin_role_sync_task, return_exceptions=True)
    await hub.stop()
    client.close()


# Create the main app without a prefix
app = FastAPI(lifespan=lifespan)

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")


# Add your routes to the router instead of directly to app
@api_router.get("/")
async def root():
    return {"message": "Hello World"}


@api_router.get("/health/live", include_in_schema=False)
async def health_live():
    return {"status": "ok"}


@api_router.get("/health/ready", include_in_schema=False)
async def health_ready():
    try:
        await client.admin.command("ping")
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Banco de dados indisponível") from exc
    return {"status": "ok", "dependencies": {"mongodb": "ok"}}


from clerk_auth import clerk_router  # noqa: E402
from routers import ai, chat, gifs, integrations, news, productivity, tickets, verse, ws  # noqa: E402

api_router.include_router(chat.router)
api_router.include_router(gifs.router)
api_router.include_router(tickets.router)
api_router.include_router(productivity.router)
api_router.include_router(integrations.router)
api_router.include_router(news.router)
api_router.include_router(verse.router)
api_router.include_router(ai.router)
api_router.include_router(ws.router)
app.include_router(clerk_router)  # /api/clerk/config and /api/__clerk/*

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=configured_cors_origins(os.environ),
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)
