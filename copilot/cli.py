from __future__ import annotations

import argparse
import uuid

from langgraph.types import Command

from langgraph.checkpoint.memory import InMemorySaver

from copilot.agent import build_agent
from copilot.config import get_embeddings, get_model, get_vector_client
from copilot.knowledge import build_index
from copilot.logs import log_event, summarize_logs
from copilot.store import Store


def _print_last_lines(path: str, count: int) -> None:
    try:
        with open(path, "r", encoding="utf-8") as file:
            lines = file.readlines()[-count:]
    except FileNotFoundError:
        lines = []

    for line in lines:
        line = line.strip()
        if line:
            print(line)


def chat() -> None:
    model = get_model()
    store = Store()
    checkpointer = InMemorySaver()
    log_path = "logs/copilot.jsonl"
    agent = build_agent(
        model,
        store,
        checkpointer=checkpointer,
        log_path=log_path,
    )

    thread_id = str(uuid.uuid4())
    print("QuickBasket support chat. Type 'new' for a new chat or 'exit' to stop.")

    while True:
        try:
            text = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if text.lower() == "exit":
            break
        if text.lower() == "new":
            thread_id = str(uuid.uuid4())
            print("Started a new chat.")
            continue

        log_event(
            log_path,
            "message_in",
            thread_id=thread_id,
            text=text,
            chars=len(text),
        )

        result = agent.invoke(
            {"messages": [{"role": "user", "content": text}]},
            config={"configurable": {"thread_id": thread_id}},
        )

        if "__interrupt__" in result:
            interrupts = result["__interrupt__"]
            for interrupt in interrupts:
                value = getattr(interrupt, "value", interrupt)
                print("Refund approval required:")
                if isinstance(value, dict):
                    for key in ("order_id", "sku", "reason", "amount"):
                        if key in value:
                            print(f"{key}: {value[key]}")
                decision = input("Approve refund? (approve/reject): ").strip().lower()
                reason = input("Decision reason: ").strip()
                if decision not in {"approve", "reject"}:
                    decision = "reject"
                    if not reason:
                        reason = "Invalid staff decision"
                log_event(
                    log_path,
                    "approval",
                    thread_id=thread_id,
                    tool="issue_refund",
                    decision=decision,
                    reason=reason,
                )
                if decision == "approve":
                    result = agent.invoke(
                        Command(resume={"decisions": [{"type": "approve"}]}),
                        config={"configurable": {"thread_id": thread_id}},
                    )
                else:
                    result = agent.invoke(
                        Command(resume={"decisions": [{"type": "reject", "message": reason}]}),
                        config={"configurable": {"thread_id": thread_id}},
                    )

        messages = result.get("messages", [])
        reply = ""
        if messages:
            final_message = messages[-1]
            reply = getattr(final_message, "text", None)
            if not reply:
                content = getattr(final_message, "content", "")
                reply = content if isinstance(content, str) else str(content)

        print("Tool activity: completed")
        print(f"Assistant: {reply}")
        log_event(
            log_path,
            "message_out",
            thread_id=thread_id,
            text=reply,
        )


def _print_summary(path: str) -> None:
    summary = summarize_logs(path)
    print("QuickBasket log summary")
    for key, value in summary.items():
        print(f"{key}: {value}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m copilot.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("chat")
    subparsers.add_parser("rebuild-index")

    logs_parser = subparsers.add_parser("logs")
    logs_parser.add_argument("--last", type=int, default=None)
    subparsers.add_parser("triage")

    args = parser.parse_args()

    if args.command == "chat":
        chat()
    elif args.command == "rebuild-index":
        import os

        client = get_vector_client()
        result = build_index(
            client,
            get_embeddings(),
            collection=os.getenv("QDRANT_COLLECTION", "quickbasket_help"),
        )
        print(f"Pages: {result['pages']}")
        print(f"Chunks: {result['chunks']}")
    elif args.command == "logs":
        log_path = "logs/copilot.jsonl"
        _print_summary(log_path)
        if args.last is not None:
            _print_last_lines(log_path, args.last)
    elif args.command == "triage":
        parser.error("triage is a bonus command and is not implemented")


if __name__ == "__main__":
    main()
