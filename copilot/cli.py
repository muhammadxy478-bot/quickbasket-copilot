from __future__ import annotations

import argparse
import json
import os
import uuid

from langgraph.types import Command

from langgraph.checkpoint.memory import InMemorySaver

from copilot.agent import build_agent
from copilot.config import get_embeddings, get_model, get_vector_client
from copilot.knowledge import build_index
from copilot.logs import log_event, summarize_logs
from copilot.store import Store
from copilot.tickets import (
    TicketDesk,
    approve_refund_ticket,
    reject_refund_ticket,
)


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


def _staff(args: argparse.Namespace) -> None:
    db_path = os.getenv("DB_PATH", "db/quickbasket.db").strip() or "db/quickbasket.db"
    store = Store(today=os.getenv("STORE_TODAY") or None, db_path=db_path)
    desk = TicketDesk(db_path)
    log_path = "logs/copilot.jsonl"
    try:
        if args.staff_command == "tickets":
            tickets = desk.open_tickets()
            if not tickets:
                print("No open tickets.")
                return
            for ticket in tickets:
                print(
                    f"{ticket['ticket_id']} [{ticket['priority']}] "
                    f"{ticket['status']} {ticket['summary']}"
                )
        elif args.staff_command == "ticket":
            ticket = desk.get(args.ticket_id)
            if ticket is None:
                print("Ticket not found.")
                return
            print(json.dumps(ticket, ensure_ascii=False, indent=2))
        elif args.staff_command == "reply":
            ticket = desk.get(args.ticket_id)
            result = desk.reply(args.ticket_id, args.text)
            if result.get("ok"):
                log_event(
                    log_path,
                    "ticket_updated",
                    ticket_id=args.ticket_id,
                    status="waiting_on_customer",
                    customer_id=ticket["customer_id"],
                )
                print(f"Updated {args.ticket_id}: waiting_on_customer")
            else:
                print(result["error"])
        elif args.staff_command == "status":
            ticket = desk.get(args.ticket_id)
            result = desk.set_status(args.ticket_id, args.status)
            if result.get("ok"):
                log_event(
                    log_path,
                    "ticket_updated",
                    ticket_id=args.ticket_id,
                    status=args.status,
                    customer_id=ticket["customer_id"],
                )
                print(f"Updated {args.ticket_id}: {args.status}")
            else:
                print(result["error"])
        elif args.staff_command == "approve":
            ticket = desk.get(args.ticket_id)
            result = approve_refund_ticket(desk, store, args.ticket_id)
            if result.get("ok"):
                log_event(
                    log_path,
                    "refund_paid",
                    refund_id=result["refund_id"],
                    amount=result["amount"],
                    customer_id=ticket["customer_id"],
                )
                log_event(
                    log_path,
                    "ticket_updated",
                    ticket_id=args.ticket_id,
                    status="resolved",
                    customer_id=ticket["customer_id"],
                )
                print(
                    f"Approved {args.ticket_id}: "
                    f"{result['refund_id']} Rs {result['amount']}; resolved"
                )
            else:
                print(result["error"])
        elif args.staff_command == "reject":
            ticket = desk.get(args.ticket_id)
            result = reject_refund_ticket(desk, args.ticket_id, args.reason)
            if result.get("ok"):
                log_event(
                    log_path,
                    "ticket_updated",
                    ticket_id=args.ticket_id,
                    status="resolved",
                    customer_id=ticket["customer_id"],
                )
                print(f"Rejected {args.ticket_id}: resolved")
            else:
                print(result["error"])
    finally:
        desk.close()
        store.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m copilot.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("chat")
    subparsers.add_parser("rebuild-index")

    logs_parser = subparsers.add_parser("logs")
    logs_parser.add_argument("--last", type=int, default=None)
    subparsers.add_parser("triage")

    staff_parser = subparsers.add_parser("staff")
    staff_subparsers = staff_parser.add_subparsers(
        dest="staff_command",
        required=True,
    )
    staff_subparsers.add_parser("tickets")
    ticket_parser = staff_subparsers.add_parser("ticket")
    ticket_parser.add_argument("ticket_id")
    reply_parser = staff_subparsers.add_parser("reply")
    reply_parser.add_argument("ticket_id")
    reply_parser.add_argument("text")
    status_parser = staff_subparsers.add_parser("status")
    status_parser.add_argument("ticket_id")
    status_parser.add_argument("status", choices=(
        "open", "in_progress", "waiting_on_customer", "resolved", "closed",
    ))
    approve_parser = staff_subparsers.add_parser("approve")
    approve_parser.add_argument("ticket_id")
    reject_parser = staff_subparsers.add_parser("reject")
    reject_parser.add_argument("ticket_id")
    reject_parser.add_argument("reason")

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
    elif args.command == "staff":
        _staff(args)


if __name__ == "__main__":
    main()
