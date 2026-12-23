from __future__ import annotations

import json
import os
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from copilot.agent import TOOL_NAMES, build_agent
from copilot.config import get_model
from copilot.logs import log_event, summarize_logs
from copilot.safety import mask_pii
from copilot.store import Store

BASE_DIR = Path(__file__).resolve().parent.parent


class ModelConfigError(RuntimeError):
    """Raised when the LLM provider environment settings are missing or invalid."""


class PendingApprovalNotFoundError(ValueError):
    """Raised when a staff approval targets a thread with no pending refund."""


def _default_log_path() -> str:
    if os.getenv("VERCEL"):
        return str(Path(tempfile.gettempdir()) / "quickbasket-copilot" / "copilot.jsonl")
    return str(BASE_DIR / "logs" / "copilot.jsonl")


def _default_today() -> str:
    configured = os.getenv("STORE_TODAY", "").strip()
    return configured or "2026-12-21"


def _extract_reply(result: dict[str, Any]) -> str:
    messages = result.get("messages", [])
    if not messages:
        return ""
    final_message = messages[-1]
    text = getattr(final_message, "text", None)
    if isinstance(text, str) and text.strip():
        return text
    content = getattr(final_message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "\n".join(parts).strip()
    return str(content)


class CopilotService:
    """Instance-scoped service coordinating Store, LangChain agent, approvals, and logs."""

    def __init__(
        self,
        *,
        model: Any = None,
        data_dir: str | None = None,
        today: str | None = None,
        log_path: str | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self.data_dir = str(data_dir or (BASE_DIR / "data"))
        self.today = today if today is not None else _default_today()
        self.log_path = str(log_path or _default_log_path())
        self.store = Store(data_dir=self.data_dir, today=self.today)
        self.checkpointer = InMemorySaver()
        self._injected_model = model
        self._agent: Any = None
        self._pending_approvals: dict[str, list[dict[str, Any]]] = {}

    def _get_agent(self) -> Any:
        if self._agent is not None:
            return self._agent

        model = self._injected_model
        if model is None:
            try:
                model = get_model()
            except RuntimeError as exc:
                raise ModelConfigError(str(exc)) from exc

        self._agent = build_agent(
            model,
            self.store,
            checkpointer=self.checkpointer,
            log_path=self.log_path,
        )
        return self._agent

    def _read_log_lines(self) -> list[dict[str, Any]]:
        path = Path(self.log_path)
        if not path.exists():
            return []
        entries: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8") as file:
            for raw in file:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    entries.append(json.loads(raw))
                except json.JSONDecodeError:
                    continue
        return entries

    def _count_log_lines(self) -> int:
        path = Path(self.log_path)
        if not path.exists():
            return 0
        with path.open("r", encoding="utf-8") as file:
            return sum(1 for line in file if line.strip())

    def _parse_pending_approvals(self, interrupts: Any) -> list[dict[str, Any]]:
        actions: list[dict[str, Any]] = []
        if not isinstance(interrupts, (list, tuple)):
            interrupts = [interrupts]

        for interrupt in interrupts:
            value = getattr(interrupt, "value", interrupt)
            if not isinstance(value, dict):
                continue

            action_requests = value.get("action_requests")
            if isinstance(action_requests, list) and action_requests:
                candidates = action_requests
            else:
                candidates = [value]

            for item in candidates:
                if not isinstance(item, dict):
                    continue
                tool_name = str(item.get("name") or item.get("tool") or "issue_refund")
                args = item.get("args")
                if not isinstance(args, dict):
                    args = {
                        k: item[k]
                        for k in ("order_id", "sku", "reason")
                        if k in item
                    }
                order_id = args.get("order_id")
                sku = args.get("sku")
                reason = args.get("reason")
                amount = item.get("amount")
                eligible = None
                eligibility_message = None

                if order_id and sku and reason:
                    check = self.store.check_refund(
                        str(order_id), str(sku), str(reason)
                    )
                    eligible = bool(check["eligible"])
                    eligibility_message = str(check["message"])
                    if amount is None:
                        amount = int(check["amount"])

                actions.append({
                    "tool": tool_name,
                    "order_id": str(order_id) if order_id is not None else None,
                    "sku": str(sku) if sku is not None else None,
                    "reason": str(reason) if reason is not None else None,
                    "amount": int(amount) if amount is not None else None,
                    "eligible": eligible,
                    "eligibility_message": eligibility_message,
                    "raw_args": dict(args),
                })

        return actions

    def _extract_turn_activity(
        self, start_line: int
    ) -> tuple[list[dict[str, Any]], bool]:
        entries = self._read_log_lines()[start_line:]
        tools_used: list[dict[str, Any]] = []
        was_blocked = False
        for entry in entries:
            event = entry.get("event")
            if event == "tool_call":
                tools_used.append({
                    "tool": str(entry.get("tool", "")),
                    "args": entry.get("args") if isinstance(entry.get("args"), dict) else {},
                    "ok": bool(entry.get("ok", True)),
                    "ms": int(entry.get("ms", 0)),
                })
            elif event in {"guardrail_blocked", "prompt_leak_blocked"}:
                was_blocked = True
        return tools_used, was_blocked

    def health(self) -> dict[str, Any]:
        api_key = os.getenv("GOOGLE_API_KEY", "").strip()
        model_setting = os.getenv("MODEL", "").strip()
        configured = bool(self._injected_model is not None or (api_key and model_setting))
        return {
            "status": "ok",
            "store_today": self.today,
            "model_configured": configured,
            "model_name": model_setting or ("injected-model" if self._injected_model else None),
            "environment": "vercel" if os.getenv("VERCEL") else "local",
            "tools": list(TOOL_NAMES),
        }

    def new_thread(self) -> str:
        return str(uuid.uuid4())

    def chat(self, message: str, thread_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            active_thread = (thread_id or "").strip() or str(uuid.uuid4())
            agent = self._get_agent()

            start_line = self._count_log_lines()
            log_event(
                self.log_path,
                "message_in",
                thread_id=active_thread,
                text=message,
                chars=len(message),
            )

            result = agent.invoke(
                {"messages": [{"role": "user", "content": message}]},
                config={"configurable": {"thread_id": active_thread}},
                context={"thread_id": active_thread},
            )

            tools_used, was_blocked = self._extract_turn_activity(start_line)

            if "__interrupt__" in result and result["__interrupt__"]:
                pending = self._parse_pending_approvals(result["__interrupt__"])
                self._pending_approvals[active_thread] = pending
                return {
                    "thread_id": active_thread,
                    "reply": "Staff approval is required before this refund can be issued. Please review the details below and approve or reject.",
                    "status": "approval_required",
                    "tools_used": tools_used,
                    "pending_approvals": pending,
                }

            self._pending_approvals.pop(active_thread, None)
            reply = mask_pii(_extract_reply(result))
            log_event(
                self.log_path,
                "message_out",
                thread_id=active_thread,
                text=reply,
            )

            return {
                "thread_id": active_thread,
                "reply": reply,
                "status": "blocked" if was_blocked else "completed",
                "tools_used": tools_used,
                "pending_approvals": [],
            }

    def resolve_approval(
        self, thread_id: str, decision: str, reason: str = ""
    ) -> dict[str, Any]:
        with self._lock:
            pending = self._pending_approvals.get(thread_id)
            if not pending:
                raise PendingApprovalNotFoundError(
                    "No pending refund approval found for this chat session. "
                    "If the serverless instance restarted, please re-send your request."
                )

            agent = self._get_agent()
            clean_reason = reason.strip() or (
                "Approved by staff" if decision == "approve" else "Rejected by staff"
            )
            start_line = self._count_log_lines()

            decisions_payload: list[dict[str, Any]] = []
            for action in pending:
                log_event(
                    self.log_path,
                    "approval",
                    thread_id=thread_id,
                    tool=action.get("tool", "issue_refund"),
                    decision=decision,
                    reason=clean_reason,
                )
                if decision == "approve":
                    decisions_payload.append({"type": "approve"})
                else:
                    decisions_payload.append(
                        {"type": "reject", "message": clean_reason}
                    )

            result = agent.invoke(
                Command(resume={"decisions": decisions_payload}),
                config={"configurable": {"thread_id": thread_id}},
                context={"thread_id": thread_id},
            )

            tools_used, was_blocked = self._extract_turn_activity(start_line)

            if "__interrupt__" in result and result["__interrupt__"]:
                next_pending = self._parse_pending_approvals(result["__interrupt__"])
                self._pending_approvals[thread_id] = next_pending
                return {
                    "thread_id": thread_id,
                    "reply": "Another refund action requires staff approval before proceeding.",
                    "status": "approval_required",
                    "tools_used": tools_used,
                    "pending_approvals": next_pending,
                }

            self._pending_approvals.pop(thread_id, None)
            reply = mask_pii(_extract_reply(result))
            log_event(
                self.log_path,
                "message_out",
                thread_id=thread_id,
                text=reply,
            )

            return {
                "thread_id": thread_id,
                "reply": reply,
                "status": "blocked" if was_blocked else "completed",
                "tools_used": tools_used,
                "pending_approvals": [],
            }

    def list_orders(self) -> list[dict[str, Any]]:
        with self._lock:
            orders: list[dict[str, Any]] = []
            for raw in self.store._orders:
                order = self.store.get_order(str(raw["order_id"]))
                if order is not None:
                    orders.append(order)
            return orders

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self.store.get_order(order_id)

    def search_products(self, query: str, include_all: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            if query.strip():
                return self.store.find_products(query)
            if not include_all:
                return []
            return [
                {
                    "sku": product["sku"],
                    "name": product["name"],
                    "category": product["category"],
                    "price": int(product["price"]),
                    "in_stock": bool(product["in_stock"]),
                }
                for product in self.store._products
            ]

    def check_refund(self, order_id: str, sku: str, reason: str) -> dict[str, Any]:
        with self._lock:
            return self.store.check_refund(order_id, sku, reason)

    def list_refunds(self) -> list[dict[str, Any]]:
        with self._lock:
            return self.store.list_refunds()

    def list_tickets(self) -> list[dict[str, Any]]:
        with self._lock:
            return self.store.list_tickets()

    def create_ticket(
        self,
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            return self.store.create_ticket(
                summary=summary,
                category=category,
                priority=priority,
                order_id=order_id or None,
            )

    def get_logs(self, limit: int = 30) -> dict[str, Any]:
        with self._lock:
            summary = summarize_logs(self.log_path)
            bounded = max(1, min(int(limit), 200))
            recent = self._read_log_lines()[-bounded:]
            recent.reverse()
            return {"summary": summary, "recent": recent}

    def get_policies(self) -> str:
        policy_file = Path(self.data_dir) / "policies.md"
        if not policy_file.exists():
            return ""
        return policy_file.read_text(encoding="utf-8")
