# Plan: Tickets, handover and staff desk

- Spec: specs/06-tickets-handover/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Implement the Phase 2 ticket desk and ticket/refund persistence using the specified SQLite-backed interfaces. Keep ticket authorization and transitions in Python, not in model instructions. Add deterministic handover detection and structured triage with rule-based priority floors and safe defaults, then connect it to the customer agent and API. Add staff terminal commands for queue inspection, replies, status changes, and refund decisions. Use in-memory SQLite, fake structured model output, and TestClient so all tests stay offline.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/tickets.py` | New | Defines `REASONS`, `STATUSES`, `MOVES`, `TicketTriage`, `apply_priority_rules`, `triage_message`, `detect_handover`, `TicketDesk`, `approve_refund_ticket`, and `reject_refund_ticket` as required by the Phase 2 contracts. |
| `copilot/store.py` | Changed | Adds `db_path` persistence for existing tickets and refunds while preserving Phase 1 behavior when no database path is supplied. |
| `copilot/customer_agent.py` | Changed after Feature 5 integration | Uses triage for every new customer ticket; sends eligible large refunds to the desk; keeps customer ownership checks and the eight-tool contract intact. |
| `copilot/api.py` | Changed after Feature 5 integration | Uses the persistent `TicketDesk`, detects handover before agent execution, returns ticket details, and logs escalation and ticket events without exposing staff-only fields. |
| `copilot/agent.py` | Changed | Connects repeated guardrail blocks to one `chat_flagged` ticket and logs the customer-scoped escalation when available. |
| `copilot/cli.py` | Changed | Adds `staff tickets`, `staff ticket`, `staff reply`, `staff status`, `staff approve`, and `staff reject` commands using the configured database. |
| `copilot/logs.py` | Changed only if needed | Supports Feature 6 operational events in the existing log schema and validates event names/fields. |
| `tests/test_tickets.py` | New | Tests ticket data, SQLite persistence, transitions, duplicate handling, sorting, triage, handover, and refund approval/rejection. |
| `tests/test_store_tools.py` | Changed | Covers persistent Store ticket/refund behavior while preserving Phase 1 cases. |
| `tests/test_customer_agent.py` | Changed after Feature 5 integration | Covers customer ticket triage, large refund ticketing, ownership, and safe ticket results. |
| `tests/test_backend_api.py` | Changed after Feature 5 integration | Covers API escalation suffix, customer ticket privacy, event logging, and customer/staff action boundaries. |
| `tests/fakes.py` | Changed only if needed | Reuses the existing scripted structured-output fake for deterministic triage tests. |

## 3. Data
Tickets are persisted in the configured SQLite database alongside the Store's refund data. The ticket record contains all fields from T2; private fields are returned only to staff. Customer projections contain only the T10 fields.

```text
ticket_id: T-0001
customer_id: C-101
order_id: QB-1001
category: refund
priority: high
status: open
reason: refund_review
summary: Review the refund request for the kettle
chat_summary: Customer reports the kettle stopped working.
created_at: ISO timestamp
updated_at: ISO timestamp
staff_reply: null
internal_note: null
refund: {"sku": "E-301", "amount": 2400}
```

`desk.for_customer(customer_id)` projects only `ticket_id`, `status`, `summary`, `order_id`, and `staff_reply`. Staff operations use `desk.get`, `desk.open_tickets`, `desk.set_status`, `desk.reply`, and `desk.add_note`.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `TicketTriage` | Structured triage fields: category, priority, language, order_id, summary, needs_human | Validated structured triage object | T6, R19–R23 |
| `apply_priority_rules(triage, text)` | Triage result and customer message | Normalized triage result with order ID and priority overrides applied | T6, R20–R23 |
| `triage_message(text, model)` | Customer message and injected chat model | `TicketTriage`; uses one structured model call and deterministic rules | T6 |
| `detect_handover(text)` | Message text | `safety`, `legal`, `asked_for_human`, or `None`, in precedence order | T4, T5 |
| `TicketDesk(db_path=":memory:")` | SQLite path | Desk with durable ticket CRUD and customer-safe projection | T1–T3, T7, T10 |
| `desk.create(customer_id, reason, summary, category="other", priority=None, order_id=None, chat_summary="", refund=None)` | Customer and ticket fields | Success with ticket ID/status/existing, or explicit error | T2, T4, T6, T7 |
| `desk.get(ticket_id)` | Ticket ID | Full staff ticket dict or `None` | T2, T11 |
| `desk.for_customer(customer_id)` | Session customer ID | List of public ticket summaries only | T10, T13 |
| `desk.open_tickets()` | None | Active tickets sorted urgent-first then oldest-first | T11 |
| `desk.set_status(ticket_id, status)` | Ticket ID and requested status | `{"ok": True}` or explicit transition error | T3, T11 |
| `desk.reply(ticket_id, text)` | Ticket ID and staff reply | Saves reply and changes status to `waiting_on_customer` | T11 |
| `desk.add_note(ticket_id, text)` | Ticket ID and internal note | Saves note without adding it to customer projection | T7, T10 |
| `approve_refund_ticket(desk, store, ticket_id)` | Desk, Store, refund ticket ID | Refund ID and amount after recheck, or error with no payment | T8, T11 |
| `reject_refund_ticket(desk, ticket_id, reason)` | Desk, ticket ID, staff reason | Saves staff reply and resolves ticket | T11 |
| `copilot.cli staff ...` | Staff subcommand and ticket arguments | Prints queue, ticket details, update, or refund decision result | T11, T13 |

## 5. Screens
No web screen is included. Customers receive ticket number/status in the existing chat and can see their public ticket projection. Staff use the terminal commands to manage the desk.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_T1_database_reopens_with_tickets_and_refunds` | T1 | `tests/test_tickets.py`, `tests/test_store_tools.py` |
| `test_T2_ticket_fields_summary_bounds_and_masking` | T2 | `tests/test_tickets.py` |
| `test_T3_only_allowed_status_moves_succeed` | T3 | `tests/test_tickets.py` |
| `test_T4_reason_defaults_and_priority_floor` | T4, T6 | `tests/test_tickets.py` |
| `test_T5_person_request_phrases_are_detected` | T5 | `tests/test_tickets.py` |
| `test_T6_triage_uses_structured_output_and_rules` | T6, R19–R23 | `tests/test_tickets.py` |
| `test_T6_triage_failure_keeps_reason_defaults` | T6 | `tests/test_tickets.py` |
| `test_T7_duplicate_order_ticket_adds_note` | T7 | `tests/test_tickets.py` |
| `test_T7_duplicate_no_order_ticket_is_reason_scoped` | T7 | `tests/test_tickets.py` |
| `test_T8_ineligible_refund_does_not_create_ticket_or_payment` | T8 | `tests/test_customer_agent.py` |
| `test_T8_small_refund_is_paid_once` | T8 | `tests/test_customer_agent.py` |
| `test_T8_large_refund_creates_ticket_without_payment` | T8 | `tests/test_customer_agent.py` |
| `test_T9_handover_reply_contains_ticket_and_sla` | T9 | `tests/test_backend_api.py` |
| `test_T10_customer_ticket_projection_hides_private_fields` | T10, T13 | `tests/test_tickets.py`, `tests/test_backend_api.py` |
| `test_T11_open_queue_is_priority_then_age_ordered` | T11 | `tests/test_tickets.py` |
| `test_T11_reply_waits_on_customer` | T11 | `tests/test_tickets.py` |
| `test_T11_refund_approval_rechecks_eligibility` | T11 | `tests/test_tickets.py` |
| `test_T11_refund_rejection_saves_reason_and_resolves` | T11 | `tests/test_tickets.py` |
| `test_T12_ticket_and_refund_events_include_customer_id` | T12 | `tests/test_tickets.py`, `tests/test_backend_api.py` |
| `test_T13_customer_operations_cannot_change_status_or_approve` | T13 | `tests/test_backend_api.py` |
| `test_T11_staff_cli_commands_use_shared_database` | T1, T11 | `tests/test_tickets.py` |

The minimum of 12 new tests is exceeded by this focused plan. Tests use `TicketDesk(":memory:")` or temporary SQLite files and never call a live model or payment provider.

## 7. Risks
- Feature 5 is already included in this branch. Preserve its authentication, CORS, 401, logging, customer-isolation, and eight-tool contracts while adding Feature 6 hooks.
- Store and TicketDesk must share one SQLite database file without losing Phase 1 behavior for callers that omit `db_path`.
- Duplicate detection and status changes must be atomic enough to avoid duplicate open tickets or duplicate refunds when requests race.
- Refund approval must call the Store's authoritative `issue_refund` path again; ticket metadata or triage output is never proof of eligibility.
- Triage output is model-generated and untrusted. Validate category, priority, language, order IDs, and summary length, then apply deterministic rules and safe defaults.
- Internal notes and refund details must not leak through customer ticket listings or logs.
