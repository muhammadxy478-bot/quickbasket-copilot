from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: Literal["ok"]
    store_today: str
    model_configured: bool
    model_name: str | None
    environment: Literal["vercel", "local"]
    tools: list[str]


class ChatRequest(BaseModel):
    message: str
    thread_id: str | None = None


class ToolActivityItem(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    ok: bool = True
    ms: int = 0


class PendingApprovalAction(BaseModel):
    tool: str
    order_id: str | None = None
    sku: str | None = None
    reason: str | None = None
    amount: int | None = None
    eligible: bool | None = None
    eligibility_message: str | None = None
    raw_args: dict[str, Any] = Field(default_factory=dict)


class ChatResponse(BaseModel):
    thread_id: str
    reply: str
    status: Literal["completed", "approval_required", "blocked"]
    tools_used: list[ToolActivityItem] = Field(default_factory=list)
    pending_approvals: list[PendingApprovalAction] = Field(default_factory=list)


class ApprovalDecisionRequest(BaseModel):
    thread_id: str
    decision: Literal["approve", "reject"]
    reason: str = ""


class NewThreadResponse(BaseModel):
    thread_id: str


class ProductSearchResponse(BaseModel):
    query: str
    count: int
    products: list[dict[str, Any]]


class RefundCheckRequest(BaseModel):
    order_id: str
    sku: str
    reason: str


class RefundCheckResponse(BaseModel):
    eligible: bool
    amount: int
    message: str


class TicketCreateRequest(BaseModel):
    summary: str
    category: str
    priority: str
    order_id: str | None = None


class LogsResponse(BaseModel):
    summary: dict[str, int]
    recent: list[dict[str, Any]]


class PoliciesResponse(BaseModel):
    content: str
