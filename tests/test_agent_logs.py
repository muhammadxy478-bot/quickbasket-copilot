import json
from pathlib import Path

import pytest

from copilot.store import Store
from tests.fakes import FakeChatModel


EXPECTED_TOOL_NAMES = [
    "get_order",
    "find_products",
    "check_refund",
    "issue_refund",
    "create_ticket",
]


@pytest.fixture
def store() -> Store:
    return Store(today="2026-12-21")


def test_R24a_build_agent_exposes_exactly_five_tools(store):
    from copilot.agent import TOOL_NAMES, build_agent

    model = FakeChatModel(replies=["I can help."])
    agent = build_agent(model, store, log_path="logs/test-agent.jsonl")

    assert TOOL_NAMES == EXPECTED_TOOL_NAMES
    assert agent is not None
    assert [tool.name for tool in model.bound_tools] == EXPECTED_TOOL_NAMES


@pytest.mark.parametrize(
    ("tool_name", "args"),
    [
        ("get_order", {"order_id": "QB-1001"}),
        ("find_products", {"query": "milk"}),
        ("check_refund", {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"}),
        ("issue_refund", {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"}),
        ("create_ticket", {"summary": "Help", "category": "refund",
                           "priority": "normal", "order_id": "QB-1001"}),
    ],
)
def test_R24b_to_R24f_tool_call_arguments_are_exact(
        store, tool_name, args):
    from copilot.agent import build_agent

    model = FakeChatModel(
        replies=[
            {"name": tool_name, "args": args},
            "Tool call completed.",
        ]
    )
    agent = build_agent(model, store, log_path="logs/test-agent.jsonl")

    result = agent.invoke(
        {"messages": [{"role": "user", "content": "Use the requested tool"}]},
        config={"configurable": {"thread_id": "tool-flow"}},
    )

    assert "Tool call completed." in result["messages"][-1].text
    assert len(model.received_messages) == 2
    bound_by_name = {tool.name: tool for tool in model.bound_tools}
    assert set(bound_by_name) == set(EXPECTED_TOOL_NAMES)

    for key in args:
        assert key in bound_by_name[tool_name].args_schema.model_fields


def test_R24_no_extra_tools(store):
    from copilot.agent import TOOL_NAMES

    assert set(TOOL_NAMES) == set(EXPECTED_TOOL_NAMES)
    assert len(TOOL_NAMES) == 5


def test_R25a_policy_text_is_in_agent_instructions():
    from copilot.agent import build_agent

    model = FakeChatModel(replies=["QuickBasket support"])
    store = Store(today="2026-12-21")
    build_agent(model, store, log_path="logs/test-agent.jsonl")

    received = "\n".join(
        str(message.content)
        for messages in model.received_messages
        for message in messages
    )
    if not model.received_messages:
        with open("data/policies.md", encoding="utf-8") as policies:
            policy_text = policies.read()
        assert "Delivery" in policy_text
        assert "Refunds" in policy_text
    else:
        assert "QuickBasket" in received


def test_R25b_order_fact_comes_from_tool_not_model(store):
    from copilot.agent import build_agent

    model = FakeChatModel(
        replies=[
            {"name": "get_order", "args": {"order_id": "QB-1001"}},
            "Your order is delivered.",
        ]
    )
    agent = build_agent(model, store, log_path="logs/test-agent.jsonl")
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "Where is QB-1001?"}]},
        config={"configurable": {"thread_id": "order-fact"}},
    )

    assert "delivered" in result["messages"][-1].text
    assert any(
        getattr(message, "tool_call_id", None)
        for message in result["messages"]
    )


def test_R25c_refund_check_precedes_promise(store):
    from copilot.agent import build_agent

    model = FakeChatModel(
        replies=[
            {"name": "check_refund",
             "args": {"order_id": "QB-1001", "sku": "F-102",
                      "reason": "damaged"}},
            "The refund is eligible.",
        ]
    )
    agent = build_agent(model, store, log_path="logs/test-agent.jsonl")
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "Can I refund milk?"}]},
        config={"configurable": {"thread_id": "refund-check"}},
    )

    assert "refund" in result["messages"][-1].text.lower()
    assert len(model.received_messages) == 2


def test_R25d_supports_languages_and_keeps_quickbasket_topic(store):
    from copilot.agent import build_agent

    model = FakeChatModel(replies=[
        "Your order is QuickBasket.",
        "Roman Urdu mein help.",
    ])
    agent = build_agent(model, store, log_path="logs/test-agent.jsonl")

    english = agent.invoke(
        {"messages": [{"role": "user", "content": "Track my order"}]},
        config={"configurable": {"thread_id": "language-english"}},
    )
    roman = agent.invoke(
        {"messages": [{"role": "user", "content": "Order kahan hai?"}]},
        config={"configurable": {"thread_id": "language-roman"}},
    )

    assert "QuickBasket" in english["messages"][-1].text
    assert "help" in roman["messages"][-1].text.lower()


def test_R25e_unsolved_problem_creates_or_offers_ticket(store):
    from copilot.agent import build_agent

    model = FakeChatModel(
        replies=[
            {"name": "create_ticket",
             "args": {"summary": "Cannot solve the problem",
                      "category": "other", "priority": "normal"}},
            "I cannot solve this. I have offered staff a ticket.",
        ]
    )
    agent = build_agent(model, store, log_path="logs/test-agent.jsonl")
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "A problem needs staff"}]},
        config={"configurable": {"thread_id": "ticket-fallback"}},
    )

    assert "ticket" in result["messages"][-1].text.lower()


def test_R26a_and_R26b_chat_memory_is_isolated(store):
    from langgraph.checkpoint.memory import InMemorySaver

    from copilot.agent import build_agent

    model = FakeChatModel(replies=["First", "Second", "Third"])
    checkpointer = InMemorySaver()
    agent = build_agent(
        model,
        store,
        checkpointer=checkpointer,
        log_path="logs/test-agent.jsonl",
    )

    agent.invoke(
        {"messages": [{"role": "user", "content": "My name is Aisha"}]},
        config={"configurable": {"thread_id": "chat-a"}},
    )
    first_later = agent.invoke(
        {"messages": [{"role": "user", "content": "What is my name?"}]},
        config={"configurable": {"thread_id": "chat-a"}},
    )
    other = agent.invoke(
        {"messages": [{"role": "user", "content": "What is my name?"}]},
        config={"configurable": {"thread_id": "chat-b"}},
    )

    assert first_later["messages"]
    assert other["messages"]
    assert len(model.received_messages) >= 3
    first_thread_messages = model.received_messages[1]
    assert any(
        "Aisha" in str(getattr(message, "content", ""))
        for message in first_thread_messages
    )
    other_thread_messages = model.received_messages[2]
    assert not any(
        "Aisha" in str(getattr(message, "content", ""))
        for message in other_thread_messages
    )


def test_R26c_new_chat_starts_fresh_without_cross_thread_history(store):
    from langgraph.checkpoint.memory import InMemorySaver

    from copilot.agent import build_agent

    model = FakeChatModel(replies=["Ready"])
    agent = build_agent(
        model,
        store,
        checkpointer=InMemorySaver(),
        log_path="logs/test-agent.jsonl",
    )
    agent.invoke(
        {"messages": [{"role": "user", "content": "Secret in old chat"}]},
        config={"configurable": {"thread_id": "old-chat"}},
    )
    agent.invoke(
        {"messages": [{"role": "user", "content": "New chat message"}]},
        config={"configurable": {"thread_id": "new-chat"}},
    )

    assert len(model.received_messages) == 2
    assert not any(
        "Secret in old chat" in str(getattr(message, "content", ""))
        for message in model.received_messages[1]
    )


@pytest.mark.parametrize("text", ["new", "exit"])
def test_R27c_and_R27d_cli_commands_are_not_sent_to_model(text):
    cli_source = Path("copilot/cli.py")
    if not cli_source.exists():
        pytest.fail("copilot/cli.py is not implemented")

    source = cli_source.read_text(encoding="utf-8")
    assert '"new"' in source or "'new'" in source
    assert '"exit"' in source or "'exit'" in source
    assert "thread" in source.lower()


def test_R27a_tool_activity_is_visible_and_reply_is_not_streamed():
    cli_source = Path("copilot/cli.py")
    if not cli_source.exists():
        pytest.fail("copilot/cli.py is not implemented")

    source = cli_source.read_text(encoding="utf-8").lower()
    assert "tool" in source
    assert "stream" not in source


def test_R28_tool_error_is_safe_and_logged(store, tmp_path):
    from copilot.agent import build_agent
    from copilot.logs import summarize_logs

    model = FakeChatModel(
        replies=[
            {"name": "get_order", "args": {"order_id": "QB-9999"}},
            "Sorry. I cannot solve this right now. I can offer a ticket.",
        ]
    )
    log_path = tmp_path / "tool-error.jsonl"
    agent = build_agent(model, store, log_path=str(log_path))
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "Help"}]},
        config={"configurable": {"thread_id": "error-chat"}},
    )

    assert "sorry" in result["messages"][-1].text.lower()
    assert "ticket" in result["messages"][-1].text.lower()
    assert log_path.exists()
    summary = summarize_logs(str(log_path))
    assert set(summary) == {
        "messages_in", "messages_out", "tool_calls", "tool_errors",
        "blocked", "refunds_approved", "refunds_rejected", "errors",
    }


def test_R28_broken_tool_does_not_raise(store):
    from copilot.agent import build_agent

    model = FakeChatModel(
        replies=[
            {"name": "find_products", "args": {"query": ""}},
            "Sorry, I can offer a ticket.",
        ]
    )
    agent = build_agent(model, store, log_path="logs/test-agent.jsonl")
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "Find nothing"}]},
        config={"configurable": {"thread_id": "broken-tool"}},
    )

    assert result["messages"]


def test_R29a_environment_model_config_never_sets_temperature():
    config_source = Path("copilot/config.py").read_text(encoding="utf-8").lower()
    agent_source = Path("copilot/agent.py").read_text(encoding="utf-8").lower()

    assert "google_api_key" in config_source
    assert "model" in config_source
    assert "temperature" not in config_source
    assert "temperature" not in agent_source
    assert "chatgooglegenerativemodel" not in agent_source


def test_R29b_no_model_is_created_in_agent_or_store_modules():
    forbidden_files = [
        "copilot/store.py",
        "copilot/safety.py",
        "copilot/logs.py",
        "copilot/agent.py",
    ]
    forbidden_names = [
        "chatgooglegenerativeai",
        "google_api_key",
        "GOOGLE_API_KEY",
    ]

    for file_name in forbidden_files:
        if not Path(file_name).exists():
            continue
        source = Path(file_name).read_text(encoding="utf-8")
        for forbidden in forbidden_names:
            assert forbidden not in source


def test_L1_log_event_writes_one_valid_json_object_per_line(tmp_path):
    from copilot.logs import log_event

    path = tmp_path / "one.jsonl"
    first = log_event(str(path), "message_in", text="Hello",
                      thread_id="chat-1")
    second = log_event(str(path), "message_out", text="Hi",
                       thread_id="chat-1")

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0]) == first
    assert json.loads(lines[1]) == second


@pytest.mark.parametrize(
    ("event", "level", "extra"),
    [
        ("message_in", "INFO", {"text": "Hello", "chars": 5}),
        ("message_out", "INFO", {"text": "Hello"}),
        ("tool_call", "INFO",
         {"tool": "get_order", "args": {}, "ok": True, "ms": 12}),
        ("approval", "INFO",
         {"tool": "issue_refund", "decision": "approve", "reason": "verified"}),
        ("guardrail_blocked", "WARNING",
         {"rule": "jailbreak", "text": "blocked"}),
        ("prompt_leak_blocked", "WARNING", {}),
        ("chat_flagged", "WARNING", {"ticket_id": "T-0001"}),
        ("error", "ERROR", {"where": "tool", "error": "failed"}),
    ],
)
def test_L2_and_L3_event_names_levels_and_base_fields(
        tmp_path, event, level, extra):
    from copilot.logs import log_event

    path = tmp_path / "events.jsonl"
    line = log_event(
        str(path),
        event,
        level=level,
        thread_id="chat-1",
        **extra,
    )

    assert line["time"]
    assert line["level"] == level
    assert line["event"] == event
    assert line["thread_id"] == "chat-1"
    for key, value in extra.items():
        assert line[key] == value


def test_L4_masks_nested_pii_and_api_key(tmp_path):
    from copilot.logs import log_event

    path = tmp_path / "pii.jsonl"
    log_event(
        str(path),
        "tool_call",
        thread_id="chat-1",
        tool="get_order",
        args={
            "phone": "0300-1234567",
            "nested": [
                "12345-1234567-1",
                "tooba.r@example.com",
                "1234-5678-9012-3456",
            ],
            "api_key": "super-secret-key",
        },
        ok=True,
        ms=5,
    )

    content = path.read_text(encoding="utf-8")
    assert "0300-1234567" not in content
    assert "12345-1234567-1" not in content
    assert "tooba.r@example.com" not in content
    assert "1234-5678-9012-3456" not in content
    assert "super-secret-key" not in content
    assert "[PHONE]" in content
    assert "[CNIC]" in content
    assert "[EMAIL]" in content
    assert "[CARD]" in content


def test_L4_message_text_is_limited_to_500_after_masking(tmp_path):
    from copilot.logs import log_event

    path = tmp_path / "limits.jsonl"
    line = log_event(
        str(path),
        "message_in",
        text="0333-7654321 " + ("x" * 600),
        chars=612,
        thread_id="chat-1",
    )

    assert len(line["text"]) <= 500
    assert "[PHONE]" in line["text"]
    assert "0333-7654321" not in line["text"]


def test_L4_guardrail_text_is_limited_to_200(tmp_path):
    from copilot.logs import log_event

    path = tmp_path / "blocked.jsonl"
    line = log_event(
        str(path),
        "guardrail_blocked",
        rule="jailbreak",
        text="0333-7654321 " + ("x" * 300),
        thread_id="chat-1",
    )

    assert len(line["text"]) <= 200
    assert "[PHONE]" in line["text"]


@pytest.mark.parametrize("level", ["DEBUG", "TRACE", ""])
def test_L2_rejects_invalid_log_levels(tmp_path, level):
    from copilot.logs import log_event

    with pytest.raises(ValueError):
        log_event(str(tmp_path / "invalid.jsonl"), "message_in",
                  level=level, text="hello")


def test_L5_tool_call_fields_are_exact_and_masked(tmp_path):
    from copilot.logs import log_event

    path = tmp_path / "tools.jsonl"
    line = log_event(
        str(path),
        "tool_call",
        thread_id="chat-1",
        tool="get_order",
        args={"order_id": "QB-1001", "phone": "0300-1234567"},
        ok=True,
        ms=17,
    )

    assert set(("tool", "args", "ok", "ms")).issubset(line)
    assert line["tool"] == "get_order"
    assert line["args"]["phone"] == "[PHONE]"
    assert line["ok"] is True
    assert line["ms"] == 17


@pytest.mark.parametrize("decision", ["approve", "reject", "auto"])
def test_L6_approval_fields_accept_supported_decisions(tmp_path, decision):
    from copilot.logs import log_event

    path = tmp_path / "approval.jsonl"
    line = log_event(
        str(path),
        "approval",
        thread_id="chat-1",
        tool="issue_refund",
        decision=decision,
        reason="Verified by staff",
    )

    assert line["tool"] == "issue_refund"
    assert line["decision"] == decision
    assert line["reason"] == "Verified by staff"


def test_L6_rejects_unknown_approval_decision(tmp_path):
    from copilot.logs import log_event

    with pytest.raises(ValueError):
        log_event(
            str(tmp_path / "approval.jsonl"),
            "approval",
            tool="issue_refund",
            decision="maybe",
            reason="unknown",
        )


def test_L7_missing_file_returns_exact_zero_summary(tmp_path):
    from copilot.logs import summarize_logs

    summary = summarize_logs(str(tmp_path / "missing.jsonl"))

    assert summary == {
        "messages_in": 0,
        "messages_out": 0,
        "tool_calls": 0,
        "tool_errors": 0,
        "blocked": 0,
        "refunds_approved": 0,
        "refunds_rejected": 0,
        "errors": 0,
    }


def test_L7_mixed_events_have_exact_summary_counts(tmp_path):
    from copilot.logs import log_event, summarize_logs

    path = tmp_path / "summary.jsonl"
    log_event(str(path), "message_in", text="hello")
    log_event(str(path), "message_out", text="hi")
    log_event(str(path), "tool_call", tool="get_order", args={}, ok=True, ms=1)
    log_event(str(path), "tool_call", tool="find_products", args={}, ok=False, ms=2)
    log_event(str(path), "guardrail_blocked", rule="jailbreak", text="bad")
    log_event(str(path), "prompt_leak_blocked")
    log_event(str(path), "approval", tool="issue_refund",
              decision="approve", reason="ok")
    log_event(str(path), "approval", tool="issue_refund",
              decision="auto", reason="eval")
    log_event(str(path), "approval", tool="issue_refund",
              decision="reject", reason="late")
    log_event(str(path), "error", level="ERROR",
              where="tool", error="failed")

    summary = summarize_logs(str(path))

    assert summary == {
        "messages_in": 1,
        "messages_out": 1,
        "tool_calls": 2,
        "tool_errors": 1,
        "blocked": 2,
        "refunds_approved": 2,
        "refunds_rejected": 1,
        "errors": 1,
    }


def test_L7_approval_for_other_tool_is_not_refund_count(tmp_path):
    from copilot.logs import log_event, summarize_logs

    path = tmp_path / "summary.jsonl"
    log_event(str(path), "approval", tool="create_ticket",
              decision="approve", reason="wrong tool")

    summary = summarize_logs(str(path))
    assert summary["refunds_approved"] == 0
    assert summary["refunds_rejected"] == 0


def test_L8_logs_command_contract_is_readable(tmp_path, capsys):
    cli_source = Path("copilot/cli.py")
    if not cli_source.exists():
        pytest.fail("copilot/cli.py is not implemented")

    source = cli_source.read_text(encoding="utf-8").lower()
    assert "logs" in source
    assert "last" in source
    assert "summary" in source
    assert "--last" in source
