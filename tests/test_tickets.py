from __future__ import annotations

from pathlib import Path

import pytest

from copilot.store import Store
from copilot.tickets import (
    MOVES,
    REASONS,
    STATUSES,
    TicketDesk,
    TicketTriage,
    apply_priority_rules,
    approve_refund_ticket,
    detect_handover,
    reject_refund_ticket,
    triage_message,
)
from tests.fakes import FakeChatModel


def _create(
    desk: TicketDesk,
    *,
    customer_id: str = "C-101",
    reason: str = "not_found",
    order_id: str | None = None,
    summary: str = "Need help with my order",
    category: str = "other",
    priority: str | None = None,
    refund: dict | None = None,
    chat_summary: str = "Customer asks for an order update.",
) -> dict:
    return desk.create(
        customer_id,
        reason,
        summary,
        category=category,
        priority=priority,
        order_id=order_id,
        chat_summary=chat_summary,
        refund=refund,
    )


def test_T1_database_reopens_with_tickets_and_refunds(tmp_path: Path) -> None:
    db_path = str(tmp_path / "quickbasket.db")
    store = Store(today="2026-12-21", db_path=db_path)
    desk = TicketDesk(db_path)

    created = _create(desk, order_id="QB-1001")
    refund = store.issue_refund("QB-1001", "G-201", "damaged")
    reopened_store = Store(today="2026-12-21", db_path=db_path)
    reopened_desk = TicketDesk(db_path)

    assert created["ok"] is True
    assert refund["ok"] is True
    assert reopened_desk.get(created["ticket_id"])["summary"] == "Need help with my order"
    assert reopened_store.list_refunds() == [{
        "refund_id": refund["refund_id"],
        "order_id": "QB-1001",
        "sku": "G-201",
        "reason": "damaged",
        "amount": 2350,
    }]


def test_T2_ticket_fields_summary_bounds_and_masking() -> None:
    desk = TicketDesk(":memory:")

    created = _create(
        desk,
        reason="refund_review",
        category="refund",
        chat_summary="Call 0300-1234567 about this issue. " + "x" * 550,
        refund={"sku": "E-301", "amount": 2400, "refund_reason": "not_working"},
    )
    ticket = desk.get(created["ticket_id"])

    assert set(ticket) >= {
        "ticket_id", "customer_id", "order_id", "category", "priority",
        "status", "reason", "summary", "chat_summary", "created_at",
        "updated_at", "staff_reply", "internal_note", "refund",
    }
    assert 1 <= len(ticket["summary"]) <= 200
    assert len(ticket["chat_summary"]) <= 500
    assert "0300-1234567" not in ticket["chat_summary"]
    assert "[PHONE]" in ticket["chat_summary"]
    assert ticket["refund"] == {
        "sku": "E-301",
        "amount": 2400,
        "refund_reason": "not_working",
    }

    assert _create(desk, summary="")["ok"] is False
    assert _create(desk, summary="x" * 201)["ok"] is False
    assert len(desk.open_tickets()) == 1


def test_T3_only_allowed_status_moves_succeed() -> None:
    assert STATUSES == {
        "open", "in_progress", "waiting_on_customer", "resolved", "closed",
    }
    assert MOVES == {
        "open": {"in_progress", "waiting_on_customer", "resolved"},
        "in_progress": {"waiting_on_customer", "resolved"},
        "waiting_on_customer": {"in_progress", "resolved"},
        "resolved": {"closed", "in_progress"},
        "closed": set(),
    }

    for source, destinations in MOVES.items():
        for destination in destinations:
            desk = TicketDesk(":memory:")
            ticket_id = _create(desk)["ticket_id"]
            if source != "open":
                assert desk.set_status(ticket_id, source)["ok"] is True
            assert desk.set_status(ticket_id, destination)["ok"] is True
            assert desk.get(ticket_id)["status"] == destination

    desk = TicketDesk(":memory:")
    ticket_id = _create(desk)["ticket_id"]
    assert desk.set_status(ticket_id, "closed")["ok"] is False
    assert desk.get(ticket_id)["status"] == "open"


def test_T4_reason_defaults_and_priority_floor() -> None:
    assert REASONS == {
        "not_found": "normal",
        "asked_for_human": "normal",
        "refund_review": "high",
        "safety": "urgent",
        "legal": "high",
        "chat_flagged": "high",
        "tool_error": "normal",
    }
    desk = TicketDesk(":memory:")
    safety = _create(desk, reason="safety", priority="low")
    refund = _create(
        desk,
        reason="refund_review",
        priority="normal",
        order_id="QB-1001",
        refund={"sku": "G-201", "amount": 2350, "refund_reason": "damaged"},
    )

    assert desk.get(safety["ticket_id"])["priority"] == "urgent"
    assert desk.get(refund["ticket_id"])["priority"] == "high"


@pytest.mark.parametrize(
    "message",
    [
        "HUMAN please",
        "I need a REAL   PERSON",
        "Can I talk   to someone?",
        "talk to a person",
        "customer care",
        "Manager please",
        "agent   se baat",
        "insaan se baat",
        "kisi se baat",
        "banday se baat",
    ],
)
def test_T5_person_request_phrases_are_detected(message: str) -> None:
    assert detect_handover(message) == "asked_for_human"


def test_T5_unrelated_message_does_not_trigger_handover() -> None:
    assert detect_handover("Where is my delivery?") is None


def test_T4_safety_legal_and_human_handover_precedence() -> None:
    assert detect_handover("I need a lawyer and a human because there is smoke") == "safety"
    assert detect_handover("I will post this on social media, need a manager") == "legal"
    assert detect_handover("I need to talk to a person") == "asked_for_human"
    assert detect_handover("The fireplace is near the delivery") is None


def test_T6_triage_uses_structured_output_and_deterministic_rules() -> None:
    scripted = TicketTriage(
        category="other",
        priority="low",
        language="english",
        order_id=None,
        summary="Please escalate this report",
        needs_human=False,
    )
    model = FakeChatModel(structured_replies=[scripted])

    triage = triage_message(
        "Legal complaint for QB 1001; I will post on Facebook",
        model,
    )

    assert triage.category == "other"
    assert triage.priority == "high"
    assert triage.language == "english"
    assert triage.order_id == "QB-1001"
    assert triage.needs_human is True
    assert len(model.structured_replies) == 0


def test_T6_safety_triage_overrides_all_lower_priorities() -> None:
    triage = TicketTriage(
        category="complaint",
        priority="low",
        language="mixed",
        order_id=None,
        summary="Customer reports a problem",
        needs_human=False,
    )

    result = apply_priority_rules(triage, "Customer got a shock and wants a refund")

    assert result.priority == "urgent"
    assert result.needs_human is True


def test_T6_ai_order_id_must_be_present_in_customer_message() -> None:
    triage = TicketTriage(
        category="order_status",
        priority="normal",
        language="english",
        order_id="QB-1002",
        summary="Check order",
        needs_human=False,
    )

    result = apply_priority_rules(triage, "Please check my delivery")

    assert result.order_id is None


def test_T7_duplicate_order_ticket_adds_note_and_returns_same_id() -> None:
    desk = TicketDesk(":memory:")
    first = _create(desk, order_id="QB-1001", summary="Where is my order?")
    duplicate = _create(desk, order_id="QB-1001", summary="Still waiting")

    ticket = desk.get(first["ticket_id"])
    assert duplicate["ticket_id"] == first["ticket_id"]
    assert duplicate["existing"] is True
    assert "Still waiting" in ticket["internal_note"]
    assert len(desk.open_tickets()) == 1


def test_T7_refund_handover_upgrades_existing_order_ticket() -> None:
    desk = TicketDesk(":memory:")
    ordinary = _create(desk, order_id="QB-1001", reason="not_found")
    refund = _create(
        desk,
        order_id="QB-1001",
        reason="refund_review",
        category="refund",
        refund={"sku": "G-201", "amount": 2350, "refund_reason": "damaged"},
    )

    ticket = desk.get(ordinary["ticket_id"])
    assert refund["ticket_id"] == ordinary["ticket_id"]
    assert refund["existing"] is True
    assert ticket["reason"] == "refund_review"
    assert ticket["priority"] == "high"
    assert ticket["refund"]["sku"] == "G-201"


def test_T7_no_order_duplicates_are_scoped_by_customer_and_reason() -> None:
    desk = TicketDesk(":memory:")
    first = _create(desk, reason="not_found")
    repeated = _create(desk, reason="not_found", summary="Another question")
    other_reason = _create(desk, reason="asked_for_human")
    other_customer = _create(desk, customer_id="C-102", reason="not_found")

    assert repeated["ticket_id"] == first["ticket_id"]
    assert repeated["existing"] is True
    assert other_reason["ticket_id"] != first["ticket_id"]
    assert other_customer["ticket_id"] != first["ticket_id"]

    assert desk.set_status(first["ticket_id"], "resolved")["ok"] is True
    reopened_reason = _create(desk, reason="not_found")
    assert reopened_reason["ticket_id"] != first["ticket_id"]


def test_T10_customer_ticket_projection_hides_private_fields() -> None:
    desk = TicketDesk(":memory:")
    created = _create(
        desk,
        reason="refund_review",
        category="refund",
        refund={"sku": "E-301", "amount": 2400, "refund_reason": "not_working"},
    )
    desk.add_note(created["ticket_id"], "staff-only note")

    rows = desk.for_customer("C-101")

    assert set(rows[0]) == {
        "ticket_id", "status", "summary", "order_id", "staff_reply",
    }
    assert "staff-only note" not in str(rows)
    assert "refund" not in rows[0]
    assert desk.for_customer("C-102") == []


def test_T11_open_queue_is_priority_then_age_ordered() -> None:
    desk = TicketDesk(":memory:")
    normal_old = _create(desk, reason="not_found")
    urgent_old = _create(desk, reason="safety")
    urgent_new = _create(desk, reason="safety", order_id="QB-1001")
    high = _create(
        desk,
        reason="refund_review",
        order_id="QB-1002",
        refund={"sku": "F-103", "amount": 1000, "refund_reason": "damaged"},
    )
    closed = _create(desk, order_id="QB-1003")
    assert desk.set_status(closed["ticket_id"], "resolved")["ok"] is True

    ids = [row["ticket_id"] for row in desk.open_tickets()]

    assert ids == [
        urgent_old["ticket_id"],
        urgent_new["ticket_id"],
        high["ticket_id"],
        normal_old["ticket_id"],
    ]


def test_T11_reply_waits_on_customer() -> None:
    desk = TicketDesk(":memory:")
    created = _create(desk)

    result = desk.reply(created["ticket_id"], "Your rider is on the way")

    ticket = desk.get(created["ticket_id"])
    assert result["ok"] is True
    assert ticket["status"] == "waiting_on_customer"
    assert ticket["staff_reply"] == "Your rider is on the way"
    assert desk.for_customer("C-101")[0]["staff_reply"] == "Your rider is on the way"


def test_T11_refund_approval_rechecks_eligibility_and_pays_once(tmp_path: Path) -> None:
    db_path = str(tmp_path / "refund.db")
    store = Store(today="2026-12-21", db_path=db_path)
    desk = TicketDesk(db_path)
    created = _create(
        desk,
        reason="refund_review",
        order_id="QB-1001",
        refund={"sku": "G-201", "amount": 2350, "refund_reason": "damaged"},
    )

    result = approve_refund_ticket(desk, store, created["ticket_id"])

    assert result["ok"] is True
    assert result["amount"] == 2350
    assert desk.get(created["ticket_id"])["status"] == "resolved"
    assert len(store.list_refunds()) == 1
    assert approve_refund_ticket(desk, store, created["ticket_id"])["ok"] is False
    assert len(store.list_refunds()) == 1


def test_T11_refund_approval_failure_does_not_resolve_or_pay(tmp_path: Path) -> None:
    db_path = str(tmp_path / "expired-refund.db")
    store = Store(today="2026-12-30", db_path=db_path)
    desk = TicketDesk(db_path)
    created = _create(
        desk,
        reason="refund_review",
        order_id="QB-1001",
        refund={"sku": "G-201", "amount": 2350, "refund_reason": "damaged"},
    )

    result = approve_refund_ticket(desk, store, created["ticket_id"])

    assert result["ok"] is False
    assert "window" in result["error"].lower()
    assert store.list_refunds() == []
    assert desk.get(created["ticket_id"])["status"] != "resolved"


def test_T11_refund_rejection_saves_reason_and_resolves() -> None:
    desk = TicketDesk(":memory:")
    created = _create(
        desk,
        reason="refund_review",
        order_id="QB-1001",
        refund={"sku": "G-201", "amount": 2350, "refund_reason": "damaged"},
    )

    result = reject_refund_ticket(desk, created["ticket_id"], "Outside the refund window")

    assert result["ok"] is True
    ticket = desk.get(created["ticket_id"])
    assert ticket["status"] == "resolved"
    assert ticket["staff_reply"] == "Outside the refund window"


def test_T11_staff_cli_commands_use_shared_database(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    from copilot.cli import main

    db_path = str(tmp_path / "staff.db")
    store = Store(today="2026-12-21", db_path=db_path)
    desk = TicketDesk(db_path)
    ordinary = _create(desk, summary="Check my delivery")
    approved_refund = _create(
        desk,
        reason="refund_review",
        order_id="QB-1001",
        summary="Review damaged household item",
        refund={"sku": "G-201", "amount": 2350, "refund_reason": "damaged"},
    )
    rejected_refund = _create(
        desk,
        customer_id="C-102",
        reason="refund_review",
        order_id="QB-1002",
        summary="Review damaged item",
        refund={"sku": "F-103", "amount": 1000, "refund_reason": "damaged"},
    )
    desk.close()
    store.close()
    monkeypatch.setenv("DB_PATH", db_path)
    monkeypatch.setenv("STORE_TODAY", "2026-12-21")
    monkeypatch.setattr("copilot.cli.log_event", lambda *args, **kwargs: {})

    def run(*arguments: str) -> str:
        monkeypatch.setattr("sys.argv", ["copilot.cli", "staff", *arguments])
        main()
        return capsys.readouterr().out

    assert ordinary["ticket_id"] in run("tickets")
    assert "Check my delivery" in run("ticket", ordinary["ticket_id"])
    assert "waiting_on_customer" in run(
        "reply", ordinary["ticket_id"], "Your rider is on the way"
    )
    assert "resolved" in run("status", ordinary["ticket_id"], "resolved")
    assert "RF-0001" in run("approve", approved_refund["ticket_id"])
    assert "Rejected" in run(
        "reject", rejected_refund["ticket_id"], "Outside refund window"
    )

    reopened = TicketDesk(db_path)
    try:
        assert reopened.get(ordinary["ticket_id"])["status"] == "resolved"
        assert reopened.get(approved_refund["ticket_id"])["status"] == "resolved"
        rejected = reopened.get(rejected_refund["ticket_id"])
        assert rejected["status"] == "resolved"
        assert rejected["staff_reply"] == "Outside refund window"
    finally:
        reopened.close()
