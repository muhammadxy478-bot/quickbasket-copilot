from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from copilot.safety import mask_pii


VALID_LEVELS = {"INFO", "WARNING", "ERROR"}
VALID_EVENTS = {
    "message_in",
    "message_out",
    "tool_call",
    "approval",
    "guardrail_blocked",
    "prompt_leak_blocked",
    "chat_flagged",
    "error",
    "login",
    "escalated",
    "ticket_created",
    "ticket_updated",
    "refund_paid",
    "refund_ticket",
    "rate_limited",
}


def _recursive_mask(value: Any, key: str | None = None) -> Any:
    if key is not None and (
        ("api" in key.lower() and "key" in key.lower())
        or "secret" in key.lower()
    ):
        return "[REDACTED]"
    if isinstance(value, str):
        return mask_pii(value)
    if isinstance(value, dict):
        masked: dict[str, Any] = {}
        for child_key, child_value in value.items():
            child_name = str(child_key)
            if ("api" in child_name.lower() and "key" in child_name.lower()):
                masked[child_name] = "[REDACTED]"
            elif "secret" in child_name.lower():
                masked[child_name] = "[REDACTED]"
            else:
                masked[child_name] = _recursive_mask(child_value, child_name)
        return masked
    if isinstance(value, list):
        return [_recursive_mask(item) for item in value]
    if isinstance(value, tuple):
        return [_recursive_mask(item) for item in value]
    return value


def log_event(
    path: str,
    event: str,
    level: str = "INFO",
    **fields: Any,
) -> dict[str, Any]:
    if level not in VALID_LEVELS:
        raise ValueError("level must be INFO, WARNING or ERROR")
    if event not in VALID_EVENTS:
        raise ValueError(f"unknown event: {event}")
    if event == "approval":
        decision = fields.get("decision")
        if decision not in {"approve", "reject", "auto"}:
            raise ValueError("approval decision must be approve, reject or auto")

    line: dict[str, Any] = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "level": level,
        "event": event,
    }
    line.update(fields)

    masked = _recursive_mask(line)

    if event in {"message_in", "message_out"} and isinstance(masked.get("text"), str):
        masked["text"] = masked["text"][:500]
    if event == "guardrail_blocked" and isinstance(masked.get("text"), str):
        masked["text"] = masked["text"][:200]

    if "message_in" == event:
        text = masked.get("text")
        if isinstance(text, str):
            masked["chars"] = len(text)

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("a", encoding="utf-8") as file:
        file.write(json.dumps(masked, ensure_ascii=False) + "\n")
    return masked


def summarize_logs(path: str) -> dict[str, int]:
    summary = {
        "messages_in": 0,
        "messages_out": 0,
        "tool_calls": 0,
        "tool_errors": 0,
        "blocked": 0,
        "refunds_approved": 0,
        "refunds_rejected": 0,
        "errors": 0,
    }

    log_path = Path(path)
    if not log_path.exists():
        return summary

    with log_path.open("r", encoding="utf-8") as file:
        for raw_line in file:
            if not raw_line.strip():
                continue
            try:
                line = json.loads(raw_line)
            except json.JSONDecodeError:
                continue

            event = line.get("event")
            if event == "message_in":
                summary["messages_in"] += 1
            elif event == "message_out":
                summary["messages_out"] += 1
            elif event == "tool_call":
                summary["tool_calls"] += 1
                if line.get("ok") is False:
                    summary["tool_errors"] += 1
            elif event in {"guardrail_blocked", "prompt_leak_blocked"}:
                summary["blocked"] += 1
            elif event == "approval" and line.get("tool") == "issue_refund":
                decision = line.get("decision")
                if decision in {"approve", "auto"}:
                    summary["refunds_approved"] += 1
                elif decision == "reject":
                    summary["refunds_rejected"] += 1

            if line.get("level") == "ERROR":
                summary["errors"] += 1

    return summary
