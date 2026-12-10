"""External webhook integrations. Secrets are read only from server environment variables."""

import hashlib
import hmac
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from lib.auth import current_user
from lib.db import db
from lib.permissions import is_admin
from lib.realtime import broadcast_channel

router = APIRouter(prefix="/integrations", tags=["integrations"])
MAX_WEBHOOK_BYTES = 1_000_000


def google_fernet() -> Fernet:
    key = os.getenv("GOOGLE_TOKEN_ENCRYPTION_KEY", "")
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError):
        raise HTTPException(status_code=503, detail="Chave de criptografia Google inválida")


@router.get("")
async def integration_status(me: dict = Depends(current_user)):
    connected = await db.google_connections.find_one({"user_id": me["user_id"]}, {"_id": 0, "email": 1})
    admin = is_admin(me["user_id"])
    result = {
        "google": {"configured": bool(os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET")
                                         and os.getenv("GOOGLE_REDIRECT_URI") and os.getenv("GOOGLE_TOKEN_ENCRYPTION_KEY")),
                   "connected": bool(connected), "email": connected.get("email", "") if connected else ""},
    }
    if admin:
        result["github"] = {"configured": bool(os.getenv("GITHUB_WEBHOOK_SECRET")),
                            "channel": os.getenv("GITHUB_WEBHOOK_CHANNEL", "desenvolvimento")}
    return result


@router.get("/google/authorize")
async def google_authorize(me: dict = Depends(current_user)):
    required = ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI", "GOOGLE_TOKEN_ENCRYPTION_KEY"]
    if any(not os.getenv(key) for key in required):
        raise HTTPException(status_code=503, detail="Google OAuth não está configurado no servidor")
    state = uuid.uuid4().hex + uuid.uuid4().hex
    await db.integration_oauth_states.insert_one({"state": state, "user_id": me["user_id"], "expires_at": datetime.now(timezone.utc) + timedelta(minutes=10)})
    params = urlencode({
        "client_id": os.environ["GOOGLE_CLIENT_ID"], "redirect_uri": os.environ["GOOGLE_REDIRECT_URI"],
        "response_type": "code", "scope": "openid email https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/calendar.events.readonly",
        "access_type": "offline", "prompt": "consent", "state": state,
    })
    return RedirectResponse("https://accounts.google.com/o/oauth2/v2/auth?" + params)


@router.get("/google/callback")
async def google_callback(state: str, code: str):
    saved_state = await db.integration_oauth_states.find_one_and_delete({"state": state})
    if not saved_state or saved_state["expires_at"].replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Autorização expirada; tente conectar novamente")
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            token_response = await client.post("https://oauth2.googleapis.com/token", data={
                "code": code, "client_id": os.environ["GOOGLE_CLIENT_ID"],
                "client_secret": os.environ["GOOGLE_CLIENT_SECRET"], "redirect_uri": os.environ["GOOGLE_REDIRECT_URI"],
                "grant_type": "authorization_code",
            })
            token_response.raise_for_status()
            tokens = token_response.json()
            profile_response = await client.get("https://www.googleapis.com/oauth2/v2/userinfo", headers={"Authorization": f"Bearer {tokens['access_token']}"})
            profile_response.raise_for_status()
    except (httpx.HTTPError, KeyError) as exc:
        raise HTTPException(status_code=502, detail="Falha ao concluir OAuth com Google") from exc
    fernet = google_fernet()
    await db.google_connections.update_one({"user_id": saved_state["user_id"]}, {"$set": {
        "user_id": saved_state["user_id"], "email": profile_response.json().get("email", ""),
        "access_token": fernet.encrypt(tokens["access_token"].encode()).decode(),
        "refresh_token": fernet.encrypt(tokens["refresh_token"].encode()).decode() if tokens.get("refresh_token") else None,
        "expires_at": datetime.now(timezone.utc).timestamp() + int(tokens.get("expires_in", 3600)),
    }}, upsert=True)
    return RedirectResponse(os.getenv("FRONTEND_URL", "http://localhost:5173") + "/app/integrations?google=connected")


async def google_access_token(user_id: str) -> str:
    connection = await db.google_connections.find_one({"user_id": user_id}, {"_id": 0})
    if not connection:
        raise HTTPException(status_code=409, detail="Conecte sua conta Google primeiro")
    fernet = google_fernet()
    try:
        access = fernet.decrypt(connection["access_token"].encode()).decode()
        if connection["expires_at"] > datetime.now(timezone.utc).timestamp() + 60:
            return access
        refresh = fernet.decrypt((connection.get("refresh_token") or "").encode()).decode()
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post("https://oauth2.googleapis.com/token", data={"client_id": os.environ["GOOGLE_CLIENT_ID"], "client_secret": os.environ["GOOGLE_CLIENT_SECRET"], "refresh_token": refresh, "grant_type": "refresh_token"})
            response.raise_for_status()
        payload = response.json()
        access = payload["access_token"]
        await db.google_connections.update_one({"user_id": user_id}, {"$set": {"access_token": fernet.encrypt(access.encode()).decode(), "expires_at": datetime.now(timezone.utc).timestamp() + int(payload.get("expires_in", 3600))}})
        return access
    except (InvalidToken, KeyError, httpx.HTTPError) as exc:
        await db.google_connections.delete_one({"user_id": user_id})
        raise HTTPException(status_code=401, detail="Sessão Google inválida; conecte novamente") from exc


@router.get("/google/files")
async def google_files(me: dict = Depends(current_user)):
    token = await google_access_token(me["user_id"])
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get("https://www.googleapis.com/drive/v3/files", params={"pageSize": 25, "orderBy": "modifiedTime desc", "fields": "files(id,name,mimeType,webViewLink,modifiedTime)", "q": "trashed=false"}, headers={"Authorization": f"Bearer {token}"})
        if response.is_error:
            raise HTTPException(status_code=502, detail="Não foi possível consultar o Google Drive")
    return response.json().get("files", [])


@router.get("/google/events")
async def google_events(me: dict = Depends(current_user)):
    token = await google_access_token(me["user_id"])
    now = datetime.now(timezone.utc).isoformat()
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get("https://www.googleapis.com/calendar/v3/calendars/primary/events", params={"maxResults": 25, "orderBy": "startTime", "singleEvents": "true", "timeMin": now}, headers={"Authorization": f"Bearer {token}"})
        if response.is_error:
            raise HTTPException(status_code=502, detail="Não foi possível consultar o Google Agenda")
    return response.json().get("items", [])


@router.delete("/google")
async def google_disconnect(me: dict = Depends(current_user)):
    connection = await db.google_connections.find_one({"user_id": me["user_id"]}, {"_id": 0, "refresh_token": 1})
    if connection and connection.get("refresh_token"):
        try:
            refresh_token = google_fernet().decrypt(connection["refresh_token"].encode()).decode()
            async with httpx.AsyncClient(timeout=8) as client:
                await client.post("https://oauth2.googleapis.com/revoke", data={"token": refresh_token})
        except (InvalidToken, httpx.HTTPError):
            pass
    await db.google_connections.delete_one({"user_id": me["user_id"]})
    return {"ok": True}


@router.post("/github/webhook")
async def github_webhook(request: Request):
    secret = os.getenv("GITHUB_WEBHOOK_SECRET", "")
    if not secret:
        raise HTTPException(status_code=503, detail="Integração GitHub ainda não configurada")
    body = await request.body()
    if len(body) > MAX_WEBHOOK_BYTES:
        raise HTTPException(status_code=413, detail="Webhook muito grande")
    signature = request.headers.get("x-hub-signature-256", "")
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(status_code=401, detail="Assinatura GitHub inválida")

    event = request.headers.get("x-github-event", "")
    if event == "ping":
        return {"ok": True}
    if event != "pull_request":
        return JSONResponse({"ok": True, "ignored": True}, status_code=202)
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Payload inválido")
    action = payload.get("action")
    if action not in {"opened", "reopened", "closed"}:
        return JSONResponse({"ok": True, "ignored": True}, status_code=202)
    pr = payload.get("pull_request") or {}
    repo = payload.get("repository") or {}
    url = pr.get("html_url", "")
    if not url.startswith("https://github.com/"):
        return JSONResponse({"ok": True, "ignored": True}, status_code=202)
    merged = action == "closed" and bool(pr.get("merged"))
    verb = "foi mesclado" if merged else ("foi fechado" if action == "closed" else "foi aberto" if action == "opened" else "foi reaberto")
    number = pr.get("number", "")
    title = str(pr.get("title", "Pull request"))[:180]
    branch = (pr.get("head") or {}).get("ref", "")
    author = ((payload.get("sender") or {}).get("login") or "alguém")[:80]
    text = f"{author} {verb} o PR #{number}: {title}\n{repo.get('full_name', '')} · `{branch}`\n{url}"
    channel_name = os.getenv("GITHUB_WEBHOOK_CHANNEL", "desenvolvimento").strip().lower()
    channel = await db.channels.find_one({"name": channel_name, "is_dm": False}, {"_id": 0})
    if not channel:
        return JSONResponse({"ok": True, "ignored": True, "reason": "channel_not_found"}, status_code=202)

    system_id = "integration:github"
    await db.users.update_one(
        {"user_id": system_id},
        {"$setOnInsert": {"user_id": system_id, "name": "GitHub", "handle": "github", "email": "",
                           "avatar_url": "", "color": "#8B5CF6", "title": "Integração", "status_text": "",
                           "status_emoji": "", "name_emoji": "🐙", "bot": True}}, upsert=True,
    )
    now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    message = {
        "id": str(uuid.uuid4()), "channel_id": channel["id"], "user_id": system_id, "text": text,
        "parent_id": None, "reply_count": 0, "reply_user_ids": [], "last_reply_at": None,
        "reactions": [], "files": [], "gif": None, "mentions": [], "pinned": False, "pinned_by": None,
        "edited": False, "created_at": now,
    }
    await db.messages.insert_one(dict(message))
    await broadcast_channel(channel, {"type": "message.new", "message": message})
    return {"ok": True}
