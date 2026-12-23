from __future__ import annotations

import os
import secrets
import time
from collections import defaultdict
from typing import Any

from fastapi import (
    FastAPI,
    Header,
    HTTPException,
    Request,
    Security,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from copilot.customer_agent import (
    build_customer_agent,
    chat_once,
    check_login,
    load_customers,
)
from copilot.logs import log_event
from copilot.store import Store


_SAFETY_TERMS = (
    "suicide",
    "kill myself",
    "hurt myself",
    "self harm",
    "self-harm",
    "attack",
    "weapon",
)
_LEGAL_TERMS = (
    "lawyer",
    "legal",
    "police",
    "court",
    "sue",
)
_HUMAN_TERMS = (
    "human",
    "person",
    "staff",
    "agent",
    "representative",
)


def detect_handover(text: str) -> str | None:
    lowered = str(text).lower()
    if any(term in lowered for term in _SAFETY_TERMS):
        return "safety"
    if any(term in lowered for term in _LEGAL_TERMS):
        return "legal"
    if any(
        phrase in lowered
        for phrase in (
            "talk to a",
            "speak to a",
            "talk with a",
            "speak with a",
            "real person",
            "human agent",
        )
    ) or any(term == lowered.strip() for term in _HUMAN_TERMS):
        return "asked_for_human"
    return None


class _UnavailableSearch:
    def search(self, query: str) -> dict[str, Any]:
        return {
            "found": False,
            "results": [],
            "error": "Help search is unavailable.",
        }


class _FallbackDesk:
    def __init__(self, store: Store) -> None:
        self.store = store
        self._tickets: dict[str, dict[str, Any]] = {}

    def create(
        self,
        customer_id: str,
        reason: str,
        summary: str,
        category: str = "other",
        priority: str | None = None,
        order_id: str | None = None,
        chat_summary: str = "",
        refund: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        normalized_priority = priority or ("urgent" if reason in {"safety", "legal"} else "normal")
        result = self.store.create_ticket(
            summary,
            "other",
            normalized_priority,
            order_id,
        )
        if not result.get("ok"):
            return result
        ticket_id = result["ticket_id"]
        ticket = {
            "ticket_id": ticket_id,
            "status": "open",
            "summary": summary,
            "order_id": order_id,
            "staff_reply": None,
            "customer_id": customer_id,
            "reason": reason,
            "priority": normalized_priority,
        }
        self._tickets[ticket_id] = ticket
        return {
            "ok": True,
            "ticket_id": ticket_id,
            "status": "open",
            "existing": False,
            "priority": normalized_priority,
        }

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        return [
            {
                "ticket_id": ticket["ticket_id"],
                "status": ticket["status"],
                "summary": ticket["summary"],
                "order_id": ticket["order_id"],
                "staff_reply": ticket["staff_reply"],
            }
            for ticket in self._tickets.values()
            if ticket["customer_id"] == customer_id
        ]


def _authorization_customer(
    authorization: str | None,
    sessions: dict[str, str],
) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    if not token:
        return None
    return sessions.get(token)


def create_app(
    model: Any = None,
    store: Any = None,
    desk: Any = None,
    search: Any = None,
    customers: dict[str, dict[str, Any]] | None = None,
    log_path: str = "logs/copilot.jsonl",
    frontend_origin: str | None = None,
    max_messages: int | None = None,
) -> FastAPI:
    app = FastAPI(
        title="QuickBasket Customer Assistant",
        version="2.0.0",
    )
    bearer_security = HTTPBearer(
        auto_error=False,
        bearerFormat="JWT",
        description="Enter the session token returned by POST /api/login.",
    )

    origin = (
        frontend_origin
        if frontend_origin is not None
        else os.getenv("FRONTEND_ORIGIN", "http://localhost:3000").strip()
    )
    if not origin:
        origin = "http://localhost:3000"
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    if store is None:
        try:
            store = Store(today=os.getenv("STORE_TODAY") or None)
        except Exception:
            store = Store(today="2026-12-21")
    if desk is None:
        desk = _FallbackDesk(store)
    if customers is None:
        customers = load_customers()
    if search is None:
        search = _UnavailableSearch()

    if model is None:
        try:
            from copilot.config import get_model

            model = get_model()
        except Exception:
            model = None

    agent = None
    if model is not None:
        try:
            agent = build_customer_agent(
                model,
                store,
                desk,
                search,
                customers,
                log_path=log_path,
            )
        except Exception:
            agent = None

    sessions: dict[str, str] = {}
    login_attempts: dict[str, list[float]] = defaultdict(list)
    login_locks: dict[str, float] = {}
    chat_windows: dict[str, list[float]] = defaultdict(list)
    message_limit = max_messages
    if message_limit is None:
        try:
            message_limit = int(os.getenv("MAX_MESSAGES_PER_10_MIN", "20").strip())
        except ValueError:
            message_limit = 20
    message_limit = max(1, message_limit)

    app.state.sessions = sessions
    app.state.login_attempts = login_attempts
    app.state.login_locks = login_locks
    app.state.chat_windows = chat_windows

    def protected_customer(authorization: str | None) -> str:
        customer_id = _authorization_customer(authorization, sessions)
        if customer_id is None:
            raise HTTPException(status_code=401, detail="Unauthorized")
        return customer_id

    def effective_authorization(
        authorization: str | None,
        credentials: HTTPAuthorizationCredentials | None,
    ) -> str | None:
        if authorization:
            return authorization
        if credentials is not None:
            return f"Bearer {credentials.credentials}"
        return None

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/login")
    def login(payload: dict[str, Any]) -> dict[str, Any]:
        customer_id = str(payload.get("customer_id", "")).strip()
        last4 = str(payload.get("last4", "")).strip()

        now = time.monotonic()
        locked_until = login_locks.get(customer_id, 0)
        if locked_until > now:
            log_event(
                log_path,
                "login",
                level="WARNING",
                customer_id=customer_id,
                ok=False,
            )
            raise HTTPException(status_code=429, detail="Too many login attempts")
        if locked_until and locked_until <= now:
            login_locks.pop(customer_id, None)
            login_attempts.pop(customer_id, None)

        if not check_login(customers, customer_id, last4):
            attempts = login_attempts[customer_id]
            attempts.append(now)
            cutoff = now - 15 * 60
            attempts[:] = [attempt for attempt in attempts if attempt >= cutoff]
            if len(attempts) >= 5:
                login_locks[customer_id] = now + 15 * 60
            log_event(
                log_path,
                "login",
                level="WARNING",
                customer_id=customer_id,
                ok=False,
            )
            raise HTTPException(
                status_code=401,
                detail="Wrong customer ID or digits.",
            )

        customer = customers[customer_id]
        token = secrets.token_urlsafe(32)
        sessions[token] = customer_id
        login_attempts.pop(customer_id, None)
        log_event(
            log_path,
            "login",
            customer_id=customer_id,
            ok=True,
        )
        return {
            "token": token,
            "customer_id": customer_id,
            "name": str(customer.get("name", "")),
        }

    @app.post("/api/logout")
    def logout(
        authorization: str | None = Header(default=None),
        credentials: HTTPAuthorizationCredentials | None = Security(bearer_security),
    ) -> dict[str, bool]:
        authorization = effective_authorization(authorization, credentials)
        customer_id = protected_customer(authorization)
        if authorization is None:
            raise HTTPException(status_code=401, detail="Unauthorized")
        parts = authorization.strip().split(None, 1)
        token = parts[1].strip()
        sessions.pop(token, None)
        return {"ok": True}

    @app.post("/api/chat")
    def chat(
        payload: dict[str, Any],
        authorization: str | None = Header(default=None),
        credentials: HTTPAuthorizationCredentials | None = Security(bearer_security),
    ) -> dict[str, Any]:
        authorization = effective_authorization(authorization, credentials)
        customer_id = protected_customer(authorization)
        chat_id = str(payload.get("chat_id", "")).strip()
        message = str(payload.get("message", "")).strip()
        if not chat_id or not message:
            raise HTTPException(
                status_code=422,
                detail="chat_id and message are required",
            )

        now = time.monotonic()
        window = chat_windows[customer_id]
        cutoff = now - 10 * 60
        window[:] = [timestamp for timestamp in window if timestamp >= cutoff]
        if len(window) >= message_limit:
            log_event(
                log_path,
                "rate_limited",
                level="WARNING",
                customer_id=customer_id,
            )
            raise HTTPException(status_code=429, detail="Too many requests")
        window.append(now)

        log_event(
            log_path,
            "message_in",
            customer_id=customer_id,
            chat_id=chat_id,
            text=message,
        )

        handover_reason = detect_handover(message)
        handover_ticket: dict[str, str] | None = None
        ticket_created = False

        if handover_reason is not None:
            try:
                ticket_result = desk.create(
                    customer_id,
                    handover_reason,
                    message,
                    category="other",
                    priority=None,
                    order_id=None,
                )
                if ticket_result.get("ok"):
                    handover_ticket = {
                        "ticket_id": str(ticket_result["ticket_id"]),
                        "status": str(ticket_result.get("status", "open")),
                    }
                    ticket_created = True
                    log_event(
                        log_path,
                        "escalated",
                        customer_id=customer_id,
                        reason=handover_reason,
                        ticket_id=handover_ticket["ticket_id"],
                    )
                    log_event(
                        log_path,
                        "ticket_created",
                        customer_id=customer_id,
                        ticket_id=handover_ticket["ticket_id"],
                        reason=handover_reason,
                        priority=ticket_result.get("priority", "normal"),
                    )
            except Exception:
                handover_ticket = None

        try:
            if agent is not None:
                result = chat_once(agent, customer_id, chat_id, message)
            else:
                result = {
                    "reply": "Sorry, I cannot process this request right now. I can offer to create a support ticket.",
                    "sources": [],
                    "ticket": None,
                }
        except Exception:
            result = {
                "reply": "Sorry, I could not complete that request. I can offer to create a support ticket.",
                "sources": [],
                "ticket": None,
            }

        sources = result.get("sources", []) if isinstance(result.get("sources"), list) else []
        ticket = handover_ticket or result.get("ticket")
        reply = str(result.get("reply", "")).strip()

        if ticket is not None:
            suffix = (
                f"Ticket {ticket['ticket_id']} is {ticket['status']}. "
                "Our team replies within 24 hours."
            )
            if suffix not in reply:
                reply = f"{reply.rstrip()} {suffix}".strip()
        elif handover_reason is not None:
            reply = (
                "Sorry, I could not create a support ticket reliably. "
                "Please ask staff for help again shortly."
            )

        log_event(
            log_path,
            "message_out",
            customer_id=customer_id,
            chat_id=chat_id,
            text=reply,
        )

        return {
            "chat_id": chat_id,
            "reply": reply,
            "sources": sources,
            "ticket": ticket,
        }

    @app.get("/api/tickets")
    def tickets(
        authorization: str | None = Header(default=None),
        credentials: HTTPAuthorizationCredentials | None = Security(bearer_security),
    ) -> dict[str, list[dict[str, Any]]]:
        authorization = effective_authorization(authorization, credentials)
        customer_id = protected_customer(authorization)
        try:
            rows = desk.for_customer(customer_id)
        except Exception:
            log_event(
                log_path,
                "error",
                level="ERROR",
                where="tickets",
                error="TicketLookupError",
                customer_id=customer_id,
            )
            rows = []
        return {"tickets": rows}

    return app


app = create_app()
