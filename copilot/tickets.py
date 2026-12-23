from __future__ import annotations

import json
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from copilot.safety import mask_pii
from copilot.store import normalize_order_id


REASONS = {
    "not_found": "normal",
    "asked_for_human": "normal",
    "refund_review": "high",
    "safety": "urgent",
    "legal": "high",
    "chat_flagged": "high",
    "tool_error": "normal",
}
STATUSES = {
    "open",
    "in_progress",
    "waiting_on_customer",
    "resolved",
    "closed",
}
MOVES = {
    "open": {"in_progress", "waiting_on_customer", "resolved"},
    "in_progress": {"waiting_on_customer", "resolved"},
    "waiting_on_customer": {"in_progress", "resolved"},
    "resolved": {"closed", "in_progress"},
    "closed": set(),
}
PRIORITY_ORDER = {"low": 0, "normal": 1, "high": 2, "urgent": 3}
TICKET_CATEGORIES = {
    "order_status",
    "refund",
    "delivery_problem",
    "product_question",
    "complaint",
    "other",
}
LANGUAGES = {"english", "urdu", "roman_urdu", "mixed"}

_SAFETY_TERMS = (
    "fire", "smoke", "spark", "sparks", "shock", "burn", "burnt",
    "poison", "poisoning", "vomit", "vomiting", "sick", "hospital",
    "aag", "dhuan", "dhuaan", "bimar", "bimaar", "ulti",
)
_LEGAL_TERMS = (
    "lawyer", "wakeel", "court", "police", "legal", "viral",
    "social media", "facebook", "tiktok",
)
_HUMAN_TERMS = (
    "human", "real person", "talk to someone", "talk to a person",
    "customer care", "manager", "agent se baat", "insaan se baat",
    "kisi se baat", "banday se baat",
)
_ORDER_ID_PATTERN = re.compile(r"\bQB\s*-?\s*\d{4}\b", re.IGNORECASE)


class TicketTriage(BaseModel):
    category: Literal[
        "order_status",
        "refund",
        "delivery_problem",
        "product_question",
        "complaint",
        "other",
    ]
    priority: Literal["low", "normal", "high", "urgent"]
    language: Literal["english", "urdu", "roman_urdu", "mixed"]
    order_id: str | None = None
    summary: str = Field(min_length=1, max_length=120)
    needs_human: bool


def _contains_term(text: str, term: str) -> bool:
    normalized_term = " ".join(term.lower().split())
    phrase = r"\s+".join(re.escape(part) for part in normalized_term.split())
    return re.search(rf"(?<!\w){phrase}(?!\w)", text, flags=re.IGNORECASE) is not None


def _message_order_id(text: str) -> str | None:
    match = _ORDER_ID_PATTERN.search(text)
    return normalize_order_id(match.group(0)) if match is not None else None


def detect_handover(text: str) -> str | None:
    lowered = str(text).lower()
    if any(_contains_term(lowered, term) for term in _SAFETY_TERMS):
        return "safety"
    if any(_contains_term(lowered, term) for term in _LEGAL_TERMS):
        return "legal"
    if any(_contains_term(lowered, term) for term in _HUMAN_TERMS):
        return "asked_for_human"
    return None


def apply_priority_rules(triage: TicketTriage, text: str) -> TicketTriage:
    priority = triage.priority
    needs_human = triage.needs_human
    reason = detect_handover(text)
    if reason == "safety":
        priority = "urgent"
        needs_human = True
    elif reason == "legal":
        if PRIORITY_ORDER[priority] < PRIORITY_ORDER["high"]:
            priority = "high"
        needs_human = True
    elif reason == "asked_for_human":
        needs_human = True

    message_order_id = _message_order_id(text)
    triage_order_id = normalize_order_id(triage.order_id) if triage.order_id else None
    order_id = (
        message_order_id
        if message_order_id is not None
        else None
    )
    if triage_order_id == message_order_id:
        order_id = triage_order_id

    summary = mask_pii(triage.summary.strip())[:120]
    if not summary:
        summary = "Customer requested support"
    return triage.model_copy(update={
        "priority": priority,
        "needs_human": needs_human,
        "order_id": order_id,
        "summary": summary,
    })


def triage_message(text: str, model: Any) -> TicketTriage:
    structured = model.with_structured_output(TicketTriage)
    result = structured.invoke(text)
    if not isinstance(result, TicketTriage):
        result = TicketTriage.model_validate(result)
    return apply_priority_rules(result, text)


def fallback_triage(text: str, reason: str) -> TicketTriage:
    if reason not in REASONS:
        raise ValueError("Invalid ticket reason")
    summary = mask_pii(" ".join(str(text).split()))[:120]
    return apply_priority_rules(
        TicketTriage(
            category="other",
            priority=REASONS[reason],
            language="mixed",
            order_id=None,
            summary=summary or "Customer requested support",
            needs_human=reason in {"safety", "legal", "asked_for_human"},
        ),
        text,
    )


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class TicketDesk:
    def __init__(self, db_path: str = ":memory:") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(
            self.db_path,
            check_same_thread=False,
            timeout=30,
        )
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id TEXT NOT NULL,
                order_id TEXT,
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                status TEXT NOT NULL,
                reason TEXT NOT NULL,
                summary TEXT NOT NULL,
                chat_summary TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                staff_reply TEXT,
                internal_note TEXT,
                refund_json TEXT
            );
            CREATE INDEX IF NOT EXISTS tickets_customer_idx
                ON tickets(customer_id, created_at);
            CREATE INDEX IF NOT EXISTS tickets_active_order_idx
                ON tickets(customer_id, order_id, status);
            CREATE INDEX IF NOT EXISTS tickets_active_reason_idx
                ON tickets(customer_id, reason, status);
            """
        )
        self._connection.commit()

    @staticmethod
    def _ticket_id(row_id: int) -> str:
        return f"T-{row_id:04d}"

    def _get_row(self, ticket_id: str) -> sqlite3.Row | None:
        match = re.fullmatch(r"T-(\d{4,})", str(ticket_id).strip(), re.IGNORECASE)
        if match is None:
            return None
        return self._connection.execute(
            "SELECT * FROM tickets WHERE id = ?",
            (int(match.group(1)),),
        ).fetchone()

    def _row_to_ticket(self, row: sqlite3.Row) -> dict[str, Any]:
        refund = json.loads(row["refund_json"]) if row["refund_json"] else None
        return {
            "ticket_id": self._ticket_id(int(row["id"])),
            "customer_id": str(row["customer_id"]),
            "order_id": row["order_id"],
            "category": str(row["category"]),
            "priority": str(row["priority"]),
            "status": str(row["status"]),
            "reason": str(row["reason"]),
            "summary": str(row["summary"]),
            "chat_summary": str(row["chat_summary"]),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
            "staff_reply": row["staff_reply"],
            "internal_note": row["internal_note"],
            "refund": refund,
        }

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
        customer = str(customer_id).strip()
        normalized_reason = str(reason).strip().lower()
        clean_summary = mask_pii(str(summary).strip())
        clean_chat_summary = mask_pii(str(chat_summary).strip())[:500]
        if not customer:
            return {"ok": False, "error": "Customer ID is required"}
        if normalized_reason not in REASONS:
            return {"ok": False, "error": "Invalid ticket reason"}
        if not 1 <= len(clean_summary) <= 200:
            return {"ok": False, "error": "Summary must be 1 to 200 characters"}
        if category not in TICKET_CATEGORIES:
            return {"ok": False, "error": "Invalid ticket category"}

        selected_priority = priority or REASONS[normalized_reason]
        if selected_priority not in PRIORITY_ORDER:
            return {"ok": False, "error": "Invalid ticket priority"}
        if PRIORITY_ORDER[selected_priority] < PRIORITY_ORDER[REASONS[normalized_reason]]:
            selected_priority = REASONS[normalized_reason]

        normalized_order_id = None
        if order_id is not None:
            normalized_order_id = normalize_order_id(order_id)
            if normalized_order_id is None:
                return {"ok": False, "error": "Invalid order ID"}

        refund_data: dict[str, Any] | None = None
        if refund is not None:
            sku = str(refund.get("sku", "")).strip()
            amount = refund.get("amount")
            refund_reason = str(refund.get("refund_reason", "")).strip()
            if not sku or not isinstance(amount, int) or amount <= 0 or not refund_reason:
                return {"ok": False, "error": "Invalid refund ticket details"}
            refund_data = {
                "sku": sku,
                "amount": amount,
                "refund_reason": refund_reason,
            }
        if normalized_reason == "refund_review" and refund_data is None:
            return {"ok": False, "error": "Refund ticket details are required"}
        if normalized_reason != "refund_review" and refund_data is not None:
            return {"ok": False, "error": "Refund details require refund_review reason"}

        now = _timestamp()
        with self._lock:
            try:
                self._connection.execute("BEGIN IMMEDIATE")
                if normalized_order_id is not None:
                    existing = self._connection.execute(
                        """
                        SELECT * FROM tickets
                        WHERE customer_id = ? AND order_id = ?
                          AND status NOT IN ('resolved', 'closed')
                        ORDER BY id LIMIT 1
                        """,
                        (customer, normalized_order_id),
                    ).fetchone()
                else:
                    existing = self._connection.execute(
                        """
                        SELECT * FROM tickets
                        WHERE customer_id = ? AND order_id IS NULL AND reason = ?
                          AND status NOT IN ('resolved', 'closed')
                        ORDER BY id LIMIT 1
                        """,
                        (customer, normalized_reason),
                    ).fetchone()
                if existing is not None:
                    old_note = str(existing["internal_note"] or "")
                    note = f"Repeated request: {clean_summary}"
                    new_note = f"{old_note}\n{note}".strip()
                    existing_priority = str(existing["priority"])
                    priority_is_higher = (
                        PRIORITY_ORDER[selected_priority]
                        > PRIORITY_ORDER[existing_priority]
                    )
                    effective_priority = (
                        selected_priority if priority_is_higher else existing_priority
                    )
                    effective_reason = (
                        normalized_reason if priority_is_higher else str(existing["reason"])
                    )
                    effective_category = (
                        category if priority_is_higher else str(existing["category"])
                    )
                    existing_refund = existing["refund_json"]
                    effective_refund = (
                        json.dumps(refund_data)
                        if refund_data is not None
                        else existing_refund
                    )
                    self._connection.execute(
                        """
                        UPDATE tickets
                        SET internal_note = ?, updated_at = ?, priority = ?,
                            reason = ?, category = ?, refund_json = ?
                        WHERE id = ?
                        """,
                        (
                            new_note,
                            now,
                            effective_priority,
                            effective_reason,
                            effective_category,
                            effective_refund,
                            int(existing["id"]),
                        ),
                    )
                    self._connection.commit()
                    return {
                        "ok": True,
                        "ticket_id": self._ticket_id(int(existing["id"])),
                        "status": str(existing["status"]),
                        "existing": True,
                        "priority": effective_priority,
                    }

                cursor = self._connection.execute(
                    """
                    INSERT INTO tickets (
                        customer_id, order_id, category, priority, status, reason,
                        summary, chat_summary, created_at, updated_at,
                        staff_reply, internal_note, refund_json
                    ) VALUES (?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, NULL, NULL, ?)
                    """,
                    (
                        customer,
                        normalized_order_id,
                        category,
                        selected_priority,
                        normalized_reason,
                        clean_summary,
                        clean_chat_summary,
                        now,
                        now,
                        json.dumps(refund_data) if refund_data else None,
                    ),
                )
                self._connection.commit()
                ticket_id = self._ticket_id(int(cursor.lastrowid))
                return {
                    "ok": True,
                    "ticket_id": ticket_id,
                    "status": "open",
                    "existing": False,
                    "priority": selected_priority,
                }
            except sqlite3.Error:
                self._connection.rollback()
                raise

    def get(self, ticket_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._get_row(ticket_id)
            return self._row_to_ticket(row) if row is not None else None

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT id, status, summary, order_id, staff_reply
                FROM tickets WHERE customer_id = ? ORDER BY id
                """,
                (str(customer_id),),
            ).fetchall()
            return [
                {
                    "ticket_id": self._ticket_id(int(row["id"])),
                    "status": str(row["status"]),
                    "summary": str(row["summary"]),
                    "order_id": row["order_id"],
                    "staff_reply": row["staff_reply"],
                }
                for row in rows
            ]

    def open_tickets(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT * FROM tickets
                WHERE status NOT IN ('resolved', 'closed')
                ORDER BY CASE priority
                    WHEN 'urgent' THEN 0
                    WHEN 'high' THEN 1
                    WHEN 'normal' THEN 2
                    ELSE 3
                END, created_at, id
                """
            ).fetchall()
            return [self._row_to_ticket(row) for row in rows]

    def set_status(self, ticket_id: str, status: str) -> dict[str, Any]:
        if status not in STATUSES:
            return {"ok": False, "error": "Invalid ticket status"}
        with self._lock:
            try:
                self._connection.execute("BEGIN IMMEDIATE")
                row = self._get_row(ticket_id)
                if row is None:
                    self._connection.rollback()
                    return {"ok": False, "error": "Ticket not found"}
                current = str(row["status"])
                if status not in MOVES[current]:
                    self._connection.rollback()
                    return {
                        "ok": False,
                        "error": f"Cannot change ticket status from {current} to {status}",
                    }
                self._connection.execute(
                    "UPDATE tickets SET status = ?, updated_at = ? WHERE id = ?",
                    (status, _timestamp(), int(row["id"])),
                )
                self._connection.commit()
                return {"ok": True}
            except sqlite3.Error:
                self._connection.rollback()
                raise

    def reply(self, ticket_id: str, text: str) -> dict[str, Any]:
        clean_text = mask_pii(str(text).strip())
        if not clean_text:
            return {"ok": False, "error": "Reply cannot be empty"}
        with self._lock:
            try:
                self._connection.execute("BEGIN IMMEDIATE")
                row = self._get_row(ticket_id)
                if row is None:
                    self._connection.rollback()
                    return {"ok": False, "error": "Ticket not found"}
                current = str(row["status"])
                if current != "waiting_on_customer" and "waiting_on_customer" not in MOVES[current]:
                    self._connection.rollback()
                    return {
                        "ok": False,
                        "error": f"Cannot reply to a {current} ticket",
                    }
                next_status = "waiting_on_customer"
                self._connection.execute(
                    """
                    UPDATE tickets
                    SET staff_reply = ?, status = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (clean_text, next_status, _timestamp(), int(row["id"])),
                )
                self._connection.commit()
                return {"ok": True}
            except sqlite3.Error:
                self._connection.rollback()
                raise

    def add_note(self, ticket_id: str, text: str) -> dict[str, Any]:
        clean_text = mask_pii(str(text).strip())
        if not clean_text:
            return {"ok": False, "error": "Note cannot be empty"}
        with self._lock:
            row = self._get_row(ticket_id)
            if row is None:
                return {"ok": False, "error": "Ticket not found"}
            old_note = str(row["internal_note"] or "")
            new_note = f"{old_note}\n{clean_text}".strip()
            self._connection.execute(
                "UPDATE tickets SET internal_note = ?, updated_at = ? WHERE id = ?",
                (new_note, _timestamp(), int(row["id"])),
            )
            self._connection.commit()
            return {"ok": True}

    def _resolve_with_reply(self, ticket_id: str, text: str) -> dict[str, Any]:
        clean_text = mask_pii(str(text).strip())
        if not clean_text:
            return {"ok": False, "error": "Reply cannot be empty"}
        with self._lock:
            row = self._get_row(ticket_id)
            if row is None:
                return {"ok": False, "error": "Ticket not found"}
            if "resolved" not in MOVES[str(row["status"])]:
                return {
                    "ok": False,
                    "error": f"Cannot resolve a {row['status']} ticket",
                }
            self._connection.execute(
                """
                UPDATE tickets SET staff_reply = ?, status = 'resolved', updated_at = ?
                WHERE id = ?
                """,
                (clean_text, _timestamp(), int(row["id"])),
            )
            self._connection.commit()
            return {"ok": True}

    def close(self) -> None:
        with self._lock:
            self._connection.close()


def approve_refund_ticket(
    desk: TicketDesk,
    store: Any,
    ticket_id: str,
) -> dict[str, Any]:
    ticket = desk.get(ticket_id)
    if ticket is None:
        return {"ok": False, "error": "Ticket not found"}
    refund = ticket.get("refund")
    if ticket.get("reason") != "refund_review" or not isinstance(refund, dict):
        return {"ok": False, "error": "Ticket is not a refund review"}
    if ticket.get("status") in {"resolved", "closed"}:
        return {"ok": False, "error": "Refund ticket is already closed"}

    result = store.issue_refund(
        str(ticket.get("order_id") or ""),
        str(refund.get("sku") or ""),
        str(refund.get("refund_reason") or ""),
    )
    if not result.get("ok"):
        return {"ok": False, "error": str(result.get("error", "Refund is not eligible"))}

    changed = desk.set_status(ticket_id, "resolved")
    if not changed.get("ok"):
        return {"ok": False, "error": str(changed.get("error", "Could not resolve ticket"))}
    return {
        "ok": True,
        "refund_id": str(result["refund_id"]),
        "amount": int(result["amount"]),
    }


def reject_refund_ticket(
    desk: TicketDesk,
    ticket_id: str,
    reason: str,
) -> dict[str, Any]:
    ticket = desk.get(ticket_id)
    if ticket is None:
        return {"ok": False, "error": "Ticket not found"}
    if ticket.get("reason") != "refund_review" or not ticket.get("refund"):
        return {"ok": False, "error": "Ticket is not a refund review"}
    return desk._resolve_with_reply(ticket_id, reason)
