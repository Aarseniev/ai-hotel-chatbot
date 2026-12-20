"""HTTP layer: website chat API, booking form, WhatsApp webhook, admin endpoints."""

import hmac
import logging
import threading
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path
from typing import Annotated, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .agent import Assistant
from .config import ROOT, Settings
from .knowledge import load_hotel
from .notify import telegram_notifier
from .store import Store
from .tools import ToolContext, ToolError, create_booking_request
from .whatsapp import WhatsAppClient, parse_messages, valid_signature

log = logging.getLogger(__name__)


class ChatIn(BaseModel):
    session_id: str | None = Field(default=None, max_length=64)
    message: str = Field(min_length=1, max_length=2000)


class ChatOut(BaseModel):
    session_id: str
    reply: str
    source: str
    handoff: bool


class BookingIn(BaseModel):
    room_id: str = Field(max_length=40)
    check_in: str = Field(max_length=10)
    check_out: str = Field(max_length=10)
    guests: int = Field(ge=1, le=20)
    name: str = Field(min_length=2, max_length=100)
    contact: str = Field(min_length=5, max_length=120)
    notes: str = Field(default="", max_length=500)
    session_id: str | None = Field(default=None, max_length=64)
    website: str = Field(default="", max_length=200)      # honeypot, must stay empty


class StatusIn(BaseModel):
    status: Literal["pending", "confirmed", "cancelled"]


class RateLimiter:
    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= self.per_minute:
                return False
            q.append(now)
            return True


def _session(value: str | None) -> str:
    try:
        return str(uuid.UUID(value)) if value else str(uuid.uuid4())
    except ValueError:
        return str(uuid.uuid4())


def create_app(settings: Settings | None = None, *, claude_client=None,
               whatsapp_client=None) -> FastAPI:
    settings = settings or Settings.from_env()
    hotel = load_hotel(settings.hotel_config)
    store = Store(settings.database)
    notify = telegram_notifier(settings.telegram_bot_token, settings.telegram_chat_id)
    if claude_client is None and settings.ai_enabled:
        import anthropic
        claude_client = anthropic.Anthropic(max_retries=2, timeout=60)
    assistant = Assistant(hotel, store, claude_client, model=settings.claude_model,
                          effort=settings.claude_effort, notify=notify)
    if whatsapp_client is None and settings.whatsapp_enabled:
        whatsapp_client = WhatsAppClient(settings.whatsapp_token,
                                         settings.whatsapp_phone_number_id,
                                         settings.whatsapp_api_version)
    limiter = RateLimiter(settings.chat_rate_per_minute)

    app = FastAPI(title=f"{hotel.name} assistant", version="1.0")
    app.state.store, app.state.assistant = store, assistant
    if settings.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                           allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

    def client_ip(request: Request) -> str:
        return request.client.host if request.client else "?"

    def require_admin(authorization: Annotated[str | None, Header()] = None) -> None:
        if not settings.admin_token:
            raise HTTPException(404, "admin API disabled (set ADMIN_TOKEN)")
        given = (authorization or "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(given.encode(), settings.admin_token.encode()):
            raise HTTPException(401, "bad admin token")

    # --- website ---------------------------------------------------------------
    @app.get("/healthz")
    def healthz():
        return {"ok": True, "ai": assistant.client is not None,
                "whatsapp": whatsapp_client is not None}

    @app.get("/api/hotel")
    def hotel_info():
        return {"name": hotel.name, "city": hotel.city, "currency": hotel.currency,
                "phone": hotel.phone,
                "rooms": [{"id": r.id, "name": r.name, "price": r.price,
                           "capacity": r.capacity} for r in hotel.rooms]}

    @app.post("/api/chat", response_model=ChatOut)
    def chat(body: ChatIn, request: Request):
        if not limiter.allow(client_ip(request)):
            raise HTTPException(429, "Too many messages, please wait a minute.")
        session = _session(body.session_id)
        reply = assistant.answer(f"web:{session}", "web", body.message)
        return ChatOut(session_id=session, reply=reply.text, source=reply.source,
                       handoff=reply.handoff)

    @app.post("/api/booking-requests", status_code=201)
    def booking_form(body: BookingIn, request: Request):
        if body.website:                         # bots fill hidden fields
            return {"ok": True}
        if not limiter.allow("form:" + client_ip(request)):
            raise HTTPException(429, "Too many requests, please wait a minute.")
        conv = f"web:{_session(body.session_id)}"
        ctx = ToolContext(hotel, store, conv, "web form", notify)
        try:
            result = create_booking_request(ctx, body.room_id, body.check_in, body.check_out,
                                            body.guests, body.name, body.contact, body.notes)
        except ToolError as e:
            raise HTTPException(422, str(e)) from None
        return {"ok": True, **result}

    # --- WhatsApp Cloud API ------------------------------------------------------
    @app.get("/webhook/whatsapp", response_class=PlainTextResponse)
    def whatsapp_verify(mode: Annotated[str, Query(alias="hub.mode")] = "",
                        token: Annotated[str, Query(alias="hub.verify_token")] = "",
                        challenge: Annotated[str, Query(alias="hub.challenge")] = ""):
        expected = settings.whatsapp_verify_token
        if mode == "subscribe" and expected and hmac.compare_digest(token.encode(), expected.encode()):
            return challenge
        raise HTTPException(403, "verification failed")

    def handle_whatsapp(msg) -> None:
        if msg.text:
            reply = assistant.answer(f"wa:{msg.sender}", "whatsapp", msg.text)
            text = reply.text
        else:
            text = "Thanks! I can read text messages only. Please type your question."
        whatsapp_client.mark_read(msg.id)
        whatsapp_client.send_text(msg.sender, text)

    @app.post("/webhook/whatsapp")
    async def whatsapp_incoming(request: Request, background: BackgroundTasks,
                                x_hub_signature_256: Annotated[str | None, Header()] = None):
        if whatsapp_client is None:
            raise HTTPException(404, "WhatsApp is not configured")
        raw = await request.body()
        if not valid_signature(settings.whatsapp_app_secret, raw, x_hub_signature_256):
            raise HTTPException(401, "bad signature")
        try:
            payload = await request.json()
        except ValueError:
            raise HTTPException(400, "invalid JSON") from None
        for msg in parse_messages(payload):
            if store.first_time_seen(msg.id):        # Meta retries deliveries
                background.add_task(handle_whatsapp, msg)
        return {"ok": True}                          # answer fast, reply in the background

    # --- admin (reception) -------------------------------------------------------
    admin = [Depends(require_admin)]

    @app.get("/admin/bookings", dependencies=admin)
    def list_bookings(status: str | None = None):
        return store.bookings(status)

    @app.post("/admin/bookings/{booking_id}/status", dependencies=admin)
    def booking_status(booking_id: int, body: StatusIn):
        if not store.set_booking_status(booking_id, body.status):
            raise HTTPException(404, "no such booking request")
        return {"ok": True}

    @app.get("/admin/handoffs", dependencies=admin)
    def list_handoffs():
        return store.handoffs()

    @app.post("/admin/conversations/{conv_id}/release", dependencies=admin)
    def release(conv_id: str):
        """Reception is done: the assistant answers this guest again."""
        store.release_handoff(conv_id)
        return {"ok": True}

    app.mount("/", StaticFiles(directory=Path(ROOT / "static"), html=True), name="static")
    return app


def serve() -> FastAPI:
    """Entry point for `uvicorn app.main:serve --factory`."""
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return create_app()
