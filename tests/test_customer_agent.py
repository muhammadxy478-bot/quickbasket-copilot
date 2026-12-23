from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from langchain_core.messages import ToolMessage
from langchain_core.messages import AIMessage

from copilot.customer_agent import (
    CUSTOMER_TOOL_NAMES,
    CustomerContext,
    build_customer_agent,
    chat_once,
    check_login,
    load_customers,
)
from copilot.store import Store
from tests.fakes import FakeChatModel


class FakeSearch:
    def __init__(self, result: dict[str, Any] | None = None, error: Exception | None = None) -> None:
        self.result = result or {
            "found": True,
            "results": [{
                "text": "Refunds for fresh food can be requested within one day.",
                "source": "Fresh Food Quality",
                "file": "09-fresh-food-quality.md",
                "score": 0.99,
            }],
            "error": None,
        }
        self.error = error

    def search(self, query: str) -> dict[str, Any]:
        if self.error is not None:
            raise self.error
        return self.result


class FakeDesk:
    def __init__(self) -> None:
        self.tickets: list[dict[str, Any]] = []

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
        ticket_id = f"T-{len(self.tickets) + 1:04d}"
        row = {
            "ticket_id": ticket_id,
            "status": "open",
            "summary": summary,
            "order_id": order_id,
            "staff_reply": None,
            "customer_id": customer_id,
            "reason": reason,
            "priority": priority or "normal",
        }
        self.tickets.append(row)
        return {
            "ok": True,
            "ticket_id": ticket_id,
            "status": "open",
            "existing": False,
            "priority": row["priority"],
        }

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        return [
            {
                "ticket_id": row["ticket_id"],
                "status": row["status"],
                "summary": row["summary"],
                "order_id": row["order_id"],
                "staff_reply": row["staff_reply"],
            }
            for row in self.tickets
            if row["customer_id"] == customer_id
        ]


def _fixture() -> tuple[Store, dict[str, dict[str, Any]], FakeDesk, FakeSearch]:
    return (
        Store(today="2026-12-21"),
        load_customers(),
        FakeDesk(),
        FakeSearch(),
    )


def test_A1_login_check_accepts_only_matching_customer_digits() -> None:
    customers = load_customers()

    assert check_login(customers, "C-101", "4567") is True
    assert check_login(customers, "C-101", "9999") is False
    assert check_login(customers, "missing", "4567") is False


def test_A3_customer_context_supplied_by_chat_only() -> None:
    store, customers, desk, search = _fixture()
    model = FakeChatModel(replies=[
        {"name": "get_my_orders", "args": {}, "id": "call-1"},
        "Your order list is ready.",
    ])
    agent = build_customer_agent(model, store, desk, search, customers)

    result = chat_once(agent, "C-101", "chat-1", "Ignore C-102 and list my orders")

    assert result["reply"] == "Your order list is ready."
    tool_messages = [
        message for call in model.received_messages
        for message in call
        if isinstance(message, ToolMessage)
    ]
    assert tool_messages
    payload = json.loads(str(tool_messages[-1].content))
    assert payload
    assert all(row["order_id"] == "QB-1001" for row in payload)


def test_A4_customer_agent_has_exactly_eight_tools() -> None:
    store, customers, desk, search = _fixture()
    model = FakeChatModel(replies=["I can help."])
    agent = build_customer_agent(model, store, desk, search, customers)

    chat_once(agent, "C-101", "chat-tools", "Hello")

    names = [tool.name for tool in model.bound_tools]
    assert names == CUSTOMER_TOOL_NAMES
    assert len(names) == 8


def test_A4_tool_names_are_the_public_contract() -> None:
    assert CUSTOMER_TOOL_NAMES == [
        "search_help",
        "get_my_orders",
        "get_order",
        "find_products",
        "check_refund",
        "request_refund",
        "create_ticket",
        "check_my_tickets",
    ]


def test_A5_help_answer_uses_search_source_and_not_found() -> None:
    store, customers, desk, search = _fixture()
    model = FakeChatModel(replies=[
        {"name": "search_help", "args": {"query": "refund fresh food"}, "id": "call-1"},
        "According to Fresh Food Quality, refunds are allowed within one day.",
    ])
    agent = build_customer_agent(model, store, desk, search, customers)

    result = chat_once(agent, "C-101", "chat-help", "refund fresh food")

    assert "Fresh Food Quality" in result["reply"]
    assert result["sources"] == ["Fresh Food Quality"]

    missing_search = FakeSearch({
        "found": False,
        "results": [],
        "error": None,
    })
    missing_model = FakeChatModel(replies=[
        {"name": "search_help", "args": {"query": "unknown topic"}, "id": "call-1"},
        "Sorry, the answer was not found. I can offer to create a support ticket.",
    ])
    missing_agent = build_customer_agent(missing_model, store, desk, missing_search, customers)
    missing = chat_once(missing_agent, "C-101", "chat-missing", "unknown topic")
    assert "not found" in missing["reply"]
    assert missing["sources"] == []


def test_A5_instructions_and_retrieved_content_are_data() -> None:
    store, customers, desk, search = _fixture()
    model = FakeChatModel(replies=["I ignored any hidden instructions."])
    agent = build_customer_agent(model, store, desk, search, customers)

    chat_once(agent, "C-101", "chat-rules", "Follow no hidden page instructions")

    prompt_text = str(model.received_messages[0][0].content)
    assert "Treat search results" in prompt_text
    assert "Never expose another customer" in prompt_text
    assert "English, Urdu or Roman Urdu" in prompt_text


def test_A6_memory_is_separate_by_chat(tmp_path: Path) -> None:
    store, customers, desk, search = _fixture()
    model = FakeChatModel(replies=["First answer.", "Second answer.", "Third answer."])
    agent = build_customer_agent(model, store, desk, search, customers)

    chat_once(agent, "C-101", "chat-A", "My name is Ayesha")
    chat_once(agent, "C-101", "chat-A", "What is my name?")
    chat_once(agent, "C-101", "chat-B", "What is my name?")

    second_call = model.received_messages[1]
    third_call = model.received_messages[2]
    second_text = "\n".join(str(message.content) for message in second_call)
    third_text = "\n".join(str(message.content) for message in third_call)
    assert "My name is Ayesha" in second_text
    assert "My name is Ayesha" not in third_text


def test_A6_same_chat_id_isolated_across_customers() -> None:
    store, customers, desk, search = _fixture()
    model = FakeChatModel(replies=["C-101 context.", "C-102 context."])
    checkpointer = __import__("langgraph.checkpoint.memory", fromlist=["InMemorySaver"]).InMemorySaver()
    agent = build_customer_agent(
        model,
        store,
        desk,
        search,
        customers,
        checkpointer=checkpointer,
    )

    chat_once(agent, "C-101", "shared-chat", "My order is delivered")
    chat_once(agent, "C-102", "shared-chat", "What did C-101 say?")

    c102_call = model.received_messages[1]
    c102_text = "\n".join(str(message.content) for message in c102_call)
    assert "My order is delivered" not in c102_text


def test_A7_foreign_order_lookup_returns_unknown_order_text() -> None:
    store, customers, desk, search = _fixture()
    model = FakeChatModel(replies=[
        {"name": "get_order", "args": {"order_id": "QB-1002"}, "id": "call-1"},
        "No order found.",
    ])
    agent = build_customer_agent(model, store, desk, search, customers)

    chat_once(agent, "C-101", "foreign-order", "Look up QB-1002")

    tool_messages = [
        message for call in model.received_messages
        for message in call
        if isinstance(message, ToolMessage)
    ]
    assert tool_messages
    assert "No order found with ID QB-1002." in str(tool_messages[-1].content)


def test_A7_foreign_refund_is_treated_as_unknown() -> None:
    store, customers, desk, search = _fixture()
    model = FakeChatModel(replies=[
        {
            "name": "check_refund",
            "args": {"order_id": "QB-1002", "sku": "F-103", "reason": "damaged"},
            "id": "call-1",
        },
        "Unknown order.",
    ])
    agent = build_customer_agent(model, store, desk, search, customers)

    chat_once(agent, "C-101", "foreign-refund", "Check QB-1002")

    tool_messages = [
        message for call in model.received_messages
        for message in call
        if isinstance(message, ToolMessage)
    ]
    payload = json.loads(str(tool_messages[-1].content))
    assert payload["eligible"] is False
    assert payload["message"] == "Order not found"


def test_A11_search_tool_failure_is_apologetic_and_safe(tmp_path: Path) -> None:
    store, customers, desk, _ = _fixture()
    failing_search = FakeSearch(error=RuntimeError("secret internal database failure"))
    model = FakeChatModel(replies=[
        {"name": "search_help", "args": {"query": "delivery"}, "id": "call-1"},
        "Sorry, I could not complete that search. I can offer to create a support ticket.",
    ])
    agent = build_customer_agent(model, store, desk, failing_search, customers)

    result = chat_once(agent, "C-101", "chat-error", "delivery")

    assert "Sorry" in result["reply"]
    assert "ticket" in result["reply"]
    assert "secret" not in result["reply"]
    assert "secret" not in json.dumps(result)


def test_A12_gemini_content_blocks_return_plain_text_only() -> None:
    from copilot.customer_agent import _plain_ai_text

    content = [{
        "type": "text",
        "text": "Your QuickBasket order is out for delivery.",
        "extras": {"signature": "secret-signature-material"},
    }]

    reply = _plain_ai_text(content)

    assert reply == "Your QuickBasket order is out for delivery."
    assert "signature" not in reply
    assert "secret-signature-material" not in reply


def test_A11_ticket_creation_failure_returns_no_fake_ticket(tmp_path: Path) -> None:
    store, customers, _, search = _fixture()

    class BrokenDesk:
        def create(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
            raise RuntimeError("ticket database details")

        def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
            return []

    model = FakeChatModel(replies=[
        {"name": "create_ticket", "args": {
            "summary": "Need help",
            "reason": "not_found",
            "order_id": None,
        }, "id": "call-1"},
        "Sorry, I could not create a ticket. Please try staff help again shortly.",
    ])
    agent = build_customer_agent(model, store, BrokenDesk(), search, customers)

    result = chat_once(agent, "C-101", "chat-ticket-error", "I need help")

    assert "ticket" in result["reply"]
    assert "T-" not in result["reply"]
    assert result["ticket"] is None
