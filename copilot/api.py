from __future__ import annotations

import os
import secrets
import threading
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from fastapi import (
    FastAPI,
    Header,
    HTTPException,
    Request,
    Security,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles

from copilot.customer_agent import (
    build_customer_agent,
    chat_once,
    check_login,
    load_customers,
)
from copilot.logs import log_event
from copilot.store import Store
from copilot.tickets import TicketDesk, detect_handover, fallback_triage, triage_message


class _UnavailableSearch:
    def search(self, query: str) -> dict[str, Any]:
        return {
            "found": False,
            "results": [],
            "error": (
                "Help search is unavailable. Check backend configuration "
                "and the help index."
            ),
        }


def _monotonic() -> float:
    return time.monotonic()


def _build_default_search() -> Any:
    from copilot.config import get_embeddings, get_vector_client
    from copilot.knowledge import HelpSearch

    try:
        min_score = float(os.getenv("MIN_SCORE", "0.6").strip())
    except ValueError as exc:
        raise RuntimeError("MIN_SCORE must be a number") from exc

    collection = os.getenv("QDRANT_COLLECTION", "quickbasket_help").strip()
    if not collection:
        collection = "quickbasket_help"

    embeddings = get_embeddings()
    client = get_vector_client()
    return HelpSearch(
        client,
        embeddings,
        collection=collection,
        min_score=min_score,
    )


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
    web_directory = Path(__file__).resolve().parent.parent / "web"
    app.mount(
        "/web",
        StaticFiles(directory=str(web_directory)),
        name="customer_web",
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

    db_path = os.getenv("DB_PATH", "db/quickbasket.db").strip() or "db/quickbasket.db"
    if store is None:
        store = Store(today=os.getenv("STORE_TODAY") or None, db_path=db_path)
    if desk is None:
        desk = TicketDesk(db_path)
    if customers is None:
        customers = load_customers()
    search_initialization_error: str | None = None
    if search is None:
        try:
            search = _build_default_search()
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            search_initialization_error = exc.__class__.__name__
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
    guardrail_lock = threading.Lock()
    message_limit = max_messages
    if message_limit is None:
        try:
            message_limit = int(os.getenv("MAX_MESSAGES_PER_10_MIN", "20").strip())
        except ValueError as exc:
            raise RuntimeError(
                "MAX_MESSAGES_PER_10_MIN must be a positive integer"
            ) from exc
    if message_limit <= 0:
        raise RuntimeError("MAX_MESSAGES_PER_10_MIN must be a positive integer")
    message_limit = min(20, message_limit)

    app.state.sessions = sessions
    app.state.login_attempts = login_attempts
    app.state.login_locks = login_locks
    app.state.chat_windows = chat_windows
    app.state.guardrail_lock = guardrail_lock
    app.state.store = store
    app.state.ticket_desk = desk
    app.state.help_search = search
    app.state.search_initialization_error = search_initialization_error
    app.state.customer_agent = agent

    @app.get("/", include_in_schema=False)
    def customer_web() -> FileResponse:
        return FileResponse(web_directory / "index.html")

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

        with guardrail_lock:
            now = _monotonic()
            locked_until = login_locks.get(customer_id, 0)
            is_locked = locked_until > now
            if locked_until and not is_locked:
                login_locks.pop(customer_id, None)
                login_attempts.pop(customer_id, None)

            valid_login = False
            token: str | None = None
            customer: dict[str, Any] | None = None
            if not is_locked:
                valid_login = check_login(customers, customer_id, last4)
                if valid_login:
                    customer = customers[customer_id]
                    token = secrets.token_urlsafe(32)
                    sessions[token] = customer_id
                    login_attempts.pop(customer_id, None)
                else:
                    attempts = login_attempts[customer_id]
                    attempts.append(now)
                    cutoff = now - 10 * 60
                    attempts[:] = [attempt for attempt in attempts if attempt > cutoff]
                    if len(attempts) >= 5:
                        login_locks[customer_id] = now + 10 * 60

        if is_locked:
            log_event(
                log_path,
                "login",
                level="WARNING",
                customer_id=customer_id,
                ok=False,
            )
            raise HTTPException(status_code=429, detail="Too many login attempts")
        if not valid_login:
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

        assert token is not None and customer is not None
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

        with guardrail_lock:
            now = _monotonic()
            window = chat_windows[customer_id]
            cutoff = now - 10 * 60
            window[:] = [timestamp for timestamp in window if timestamp > cutoff]
            rate_limited = len(window) >= message_limit
            if not rate_limited:
                window.append(now)

        if rate_limited:
            log_event(
                log_path,
                "rate_limited",
                level="WARNING",
                customer_id=customer_id,
            )
            raise HTTPException(
                status_code=429,
                detail=(
                    "You have sent too many messages. "
                    "Please wait a few minutes before trying again."
                ),
            )

        log_event(
            log_path,
            "message_in",
            customer_id=customer_id,
            chat_id=chat_id,
            text=message,
        )

        handover_reason = detect_handover(message)
        handover_ticket: dict[str, str] | None = None

        if handover_reason is not None:
            try:
                try:
                    triage = triage_message(message, model)
                except Exception as exc:
                    log_event(
                        log_path,
                        "error",
                        level="ERROR",
                        where="ticket_triage",
                        error=exc.__class__.__name__,
                        customer_id=customer_id,
                    )
                    triage = fallback_triage(message, handover_reason)

                customer_orders = {
                    str(order_id).strip().upper()
                    for order_id in customers.get(customer_id, {}).get("order_ids", [])
                }
                order_id = (
                    triage.order_id
                    if triage.order_id in customer_orders
                    else None
                )
                ticket_result = desk.create(
                    customer_id,
                    handover_reason,
                    triage.summary,
                    category=triage.category,
                    priority=triage.priority,
                    order_id=order_id,
                    chat_summary=message,
                )
                if ticket_result.get("ok"):
                    handover_ticket = {
                        "ticket_id": str(ticket_result["ticket_id"]),
                        "status": str(ticket_result.get("status", "open")),
                    }
                    log_event(
                        log_path,
                        "escalated",
                        customer_id=customer_id,
                        reason=handover_reason,
                        ticket_id=handover_ticket["ticket_id"],
                    )
                    if ticket_result.get("existing"):
                        log_event(
                            log_path,
                            "ticket_updated",
                            customer_id=customer_id,
                            ticket_id=handover_ticket["ticket_id"],
                            status=handover_ticket["status"],
                        )
                    else:
                        log_event(
                            log_path,
                            "ticket_created",
                            customer_id=customer_id,
                            ticket_id=handover_ticket["ticket_id"],
                            reason=handover_reason,
                            priority=ticket_result.get("priority", "normal"),
                        )
                else:
                    log_event(
                        log_path,
                        "error",
                        level="ERROR",
                        where="ticket_create",
                        error="TicketCreateError",
                        customer_id=customer_id,
                    )
            except Exception as exc:
                log_event(
                    log_path,
                    "error",
                    level="ERROR",
                    where="ticket_create",
                    error=exc.__class__.__name__,
                    customer_id=customer_id,
                )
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
