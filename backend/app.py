from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.schemas import (
    ApprovalDecisionRequest,
    ChatRequest,
    ChatResponse,
    HealthResponse,
    LogsResponse,
    NewThreadResponse,
    PoliciesResponse,
    ProductSearchResponse,
    RefundCheckRequest,
    RefundCheckResponse,
    TicketCreateRequest,
)
from backend.service import (
    BASE_DIR,
    CopilotService,
    ModelConfigError,
    PendingApprovalNotFoundError,
)

FRONTEND_DIR = BASE_DIR / "frontend"

FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect width="64" height="64" rx="14" fill="#0f766e"/>'
    '<path d="M16 24h32l-4 22H20L16 24z" fill="#ffffff"/>'
    '<path d="M24 24c0-5 3.6-9 8-9s8 4 8 9" fill="none" stroke="#99f6e4" '
    'stroke-width="4" stroke-linecap="round"/>'
    "</svg>"
)


def create_app(service: CopilotService | None = None) -> FastAPI:
    app = FastAPI(
        title="QuickBasket Support Copilot API",
        version="1.0.0",
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.service = service if service is not None else CopilotService()

    def get_service(request: Request) -> CopilotService:
        return request.app.state.service

    @app.get("/api/health", response_model=HealthResponse, tags=["system"])
    def health(request: Request) -> dict[str, Any]:
        return get_service(request).health()

    @app.post("/api/chat/new", response_model=NewThreadResponse, tags=["chat"])
    def new_chat_thread(request: Request) -> dict[str, str]:
        return {"thread_id": get_service(request).new_thread()}

    @app.post("/api/chat", response_model=ChatResponse, tags=["chat"])
    def chat(payload: ChatRequest, request: Request) -> dict[str, Any]:
        svc = get_service(request)
        try:
            return svc.chat(message=payload.message, thread_id=payload.thread_id)
        except ModelConfigError as exc:
            raise HTTPException(
                status_code=503,
                detail=(
                    f"AI model is not configured: {exc}. "
                    "Set GOOGLE_API_KEY, MODEL, STORE_TODAY, and REQUESTS_PER_MINUTE "
                    "in your .env or Vercel Environment Variables."
                ),
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Copilot failed to process the message: {type(exc).__name__}",
            ) from exc

    @app.post("/api/chat/approve", response_model=ChatResponse, tags=["chat"])
    def approve_refund(
        payload: ApprovalDecisionRequest, request: Request
    ) -> dict[str, Any]:
        svc = get_service(request)
        try:
            return svc.resolve_approval(
                thread_id=payload.thread_id,
                decision=payload.decision,
                reason=payload.reason,
            )
        except PendingApprovalNotFoundError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ModelConfigError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to resume refund approval: {type(exc).__name__}",
            ) from exc

    @app.get("/api/orders", tags=["store"])
    def list_orders(request: Request) -> dict[str, Any]:
        orders = get_service(request).list_orders()
        return {"count": len(orders), "orders": orders}

    @app.get("/api/orders/{order_id}", tags=["store"])
    def get_order(order_id: str, request: Request) -> dict[str, Any]:
        order = get_service(request).get_order(order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        return order

    @app.get("/api/products", response_model=ProductSearchResponse, tags=["store"])
    def search_products(
        request: Request,
        q: str = Query(default="", description="Product name or SKU substring"),
        all_items: bool = Query(
            default=False,
            alias="all",
            description="Return the full catalog when q is empty",
        ),
    ) -> dict[str, Any]:
        products = get_service(request).search_products(q, include_all=all_items)
        return {"query": q, "count": len(products), "products": products}

    @app.post(
        "/api/refunds/check",
        response_model=RefundCheckResponse,
        tags=["store"],
    )
    def check_refund(payload: RefundCheckRequest, request: Request) -> dict[str, Any]:
        return get_service(request).check_refund(
            order_id=payload.order_id,
            sku=payload.sku,
            reason=payload.reason,
        )

    @app.get("/api/refunds", tags=["store"])
    def list_refunds(request: Request) -> dict[str, Any]:
        refunds = get_service(request).list_refunds()
        return {"count": len(refunds), "refunds": refunds}

    @app.get("/api/tickets", tags=["store"])
    def list_tickets(request: Request) -> dict[str, Any]:
        tickets = get_service(request).list_tickets()
        return {"count": len(tickets), "tickets": tickets}

    @app.post("/api/tickets", tags=["store"], status_code=201)
    def create_ticket(payload: TicketCreateRequest, request: Request) -> dict[str, Any]:
        result = get_service(request).create_ticket(
            summary=payload.summary,
            category=payload.category,
            priority=payload.priority,
            order_id=payload.order_id,
        )
        if not result.get("ok"):
            raise HTTPException(
                status_code=400,
                detail=result.get("error", "Invalid ticket payload"),
            )
        return result

    @app.get("/api/logs", response_model=LogsResponse, tags=["logs"])
    def get_logs(
        request: Request,
        limit: int = Query(default=30, ge=1, le=200),
    ) -> dict[str, Any]:
        return get_service(request).get_logs(limit=limit)

    @app.get("/api/policies", response_model=PoliciesResponse, tags=["store"])
    def get_policies(request: Request) -> dict[str, str]:
        return {"content": get_service(request).get_policies()}

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> Response:
        return Response(content=FAVICON_SVG, media_type="image/svg+xml")

    if FRONTEND_DIR.exists():
        app.mount(
            "/static",
            StaticFiles(directory=str(FRONTEND_DIR)),
            name="static",
        )

        @app.get("/", include_in_schema=False)
        def serve_index() -> FileResponse:
            return FileResponse(FRONTEND_DIR / "index.html")

    return app


app = create_app()
