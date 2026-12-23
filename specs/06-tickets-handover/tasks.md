# Tasks: Tickets, handover and staff desk

- Plan: specs/06-tickets-handover/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.
> Feature 5 is present on this branch. Preserve its existing API and customer-agent contracts while implementing the approved Feature 6 plan.

- [x] 1 (T1): Add tests proving a TicketDesk reopens persisted tickets from the same SQLite file. | Files: `tests/test_tickets.py` | Done when: ticket records remain available from a second desk instance using the same temporary database.
- [x] 2 (T1, X3): Add tests proving Store refunds and tickets persist when `db_path` is used and existing no-path behavior still works. | Files: `tests/test_store_tools.py` | Done when: a new Store using the same file can load saved items without breaking Phase 1 tests.
- [x] 3 (T2): Test the complete ticket shape, summary length limits, chat-summary length limit, and PII masking. | Files: `tests/test_tickets.py` | Done when: valid tickets have every required field and invalid summaries create no record.
- [x] 4 (T3): Test every allowed status transition and representative forbidden transitions, including closed as final. | Files: `tests/test_tickets.py` | Done when: invalid transitions return errors and leave status unchanged.
- [x] 5 (T4, T6): Test the exact reason-to-minimum-priority mapping and that triage cannot lower a reason's priority. | Files: `tests/test_tickets.py` | Done when: all seven reasons and priority-floor cases pass.
- [x] 6 (T5): Test every human-request phrase case-insensitively with extra spaces, plus non-matching text. | Files: `tests/test_tickets.py` | Done when: only the specified phrases produce `asked_for_human`.
- [x] 7 (T6): Test structured triage fields, order-ID normalization, summary bounds, safety/legal overrides, and one model structured-output call. | Files: `tests/test_tickets.py` | Done when: valid scripted outputs are normalized and deterministic rule overrides are applied.
- [x] 8 (T6): Test triage exceptions and invalid structured values. | Files: `tests/test_tickets.py` | Done when: ticket creation continues with safe reason defaults and reports no false triage data.
- [x] 9 (T7): Test duplicate open ticket reuse by customer/order and note addition. | Files: `tests/test_tickets.py` | Done when: duplicate requests return the same ID and add a note.
- [x] 10 (T7): Test no-order duplicate scoping by customer and reason; test that resolved/closed tickets are not reused. | Files: `tests/test_tickets.py` | Done when: only matching active tickets deduplicate.
- [x] 11 (T8): Test that ineligible refunds create neither payment nor ticket. | Files: `tests/test_customer_agent.py` | Done when: the refusal explains the rule and both persistent collections stay unchanged.
- [x] 12 (T8): Test an eligible refund at Rs 1,000 and verify repeat requests cannot pay twice. | Files: `tests/test_customer_agent.py` | Done when: the first request pays and subsequent requests are refused.
- [x] 13 (T8): Test an eligible refund above Rs 1,000. | Files: `tests/test_customer_agent.py` | Done when: no payment occurs and a high-priority refund ticket stores order, SKU, and amount.
- [x] 14 (T9): Test API handover for created and reused tickets. | Files: `tests/test_backend_api.py` | Done when: reply ends with ticket number, status, and “Our team replies within 24 hours.”
- [x] 15 (T10, T13): Test that customer ticket listings contain only the allowed fields and only the session customer's tickets. | Files: `tests/test_tickets.py`, `tests/test_backend_api.py` | Done when: internal notes, refund internals, and other customers' records are absent.
- [x] 16 (T11): Test active queue filtering and urgent-first/oldest-first ordering. | Files: `tests/test_tickets.py` | Done when: resolved/closed tickets are excluded and ties preserve oldest-first order.
- [x] 17 (T11): Test staff reply and all status transitions. | Files: `tests/test_tickets.py` | Done when: reply is saved, status becomes `waiting_on_customer`, and illegal changes fail.
- [x] 18 (T11): Test refund approval rechecks Store eligibility and resolves only after successful payment. | Files: `tests/test_tickets.py` | Done when: expired/already-refunded items are not paid and successful approvals issue one refund.
- [x] 19 (T11): Test refund rejection saves the reason as staff reply and resolves the ticket. | Files: `tests/test_tickets.py` | Done when: customer-visible reply contains the staff reason and no refund is paid.
- [x] 20 (T11): Test each required staff CLI command against a temporary shared database. | Files: `tests/test_tickets.py` | Done when: list, details, reply, status, approve, and reject commands call the expected desk operations.
- [x] 21 (T12): Test ticket, update, escalation, refund-paid, and refund-ticket log events. | Files: `tests/test_tickets.py`, `tests/test_backend_api.py` | Done when: correct customer IDs and operational fields are present and tokens/secrets absent.
- [x] 22 (T13): Test customer endpoints cannot approve refund tickets or change ticket status. | Files: `tests/test_backend_api.py` | Done when: no customer route performs either staff-only operation.
- [x] 23 (T1-T13): Implement the SQLite TicketDesk and persistence contract after all related test cases are in place. | Files: `copilot/tickets.py`, `copilot/store.py` | Done when: tasks 1-5 and 9-10 pass and existing Store behavior remains covered.
- [x] 24 (T4-T6): Implement handover detection and structured triage with deterministic rule overrides and safe fallback. | Files: `copilot/tickets.py` | Done when: tasks 5-8 pass with fake structured model output.
- [x] 25 (T8, T11): Implement refund-ticket approval and rejection with authoritative refund rechecks. | Files: `copilot/tickets.py` | Done when: tasks 12-13 and 18-19 pass with no payment on failed rechecks.
- [x] 26 (T4, T6-T9, T12): Integrate TicketDesk, triage, handover, and ticket logs into the Feature 5 customer agent and API. | Files: `copilot/customer_agent.py`, `copilot/api.py`, `copilot/logs.py` | Done when: tasks 11-15 and 21-22 pass without changing customer isolation or the eight-tool contract.
- [x] 27 (T11): Add the staff ticket commands using the configured persistent database. | Files: `copilot/cli.py` | Done when: task 20 passes and existing CLI commands remain available.
- [x] 28 (T1-T13): Run focused Feature 6 tests, then the full suite. | Files: `tests/test_tickets.py`, `tests/test_store_tools.py`, `tests/test_customer_agent.py`, `tests/test_backend_api.py` | Done when: at least 12 new offline tests pass and `uv run pytest` is green.
- [ ] Last: set the spec status to Done after merge | Done when: all Feature 6 acceptance criteria are implemented, verified, and merged.
