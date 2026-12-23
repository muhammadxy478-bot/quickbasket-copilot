# Spec: Tickets, handover and staff desk

- Feature: 06 Tickets, handover and staff desk
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
Customers need a dependable way to hand unresolved, sensitive, or higher-value refund issues to QuickBasket staff. Staff need a durable, prioritized queue where they can investigate, reply, update ticket status, and approve or reject refund requests without bypassing refund rules.

## 2. User stories
- As a customer, I want my unresolved issue sent to staff with a useful summary, so that I do not have to repeat the details.
- As a customer, I want repeat requests about the same open issue to reuse one ticket, so that I do not create duplicate work.
- As a customer, I want large eligible refunds reviewed by staff instead of paid automatically, so that refunds above the automatic limit receive human review.
- As a staff member, I want to find and inspect prioritized tickets, reply, and update statuses, so that I can resolve customer issues.
- As a staff member, I want refund approval to recheck all refund rules, so that an item that is no longer eligible is never paid.

## 3. Rules
- T1: Tickets and refunds survive restarts in the configured SQLite database. Separate stores using the same database file see the same saved records.
- T2: A ticket has a unique number, customer ID, optional order ID, category, priority, status, reason, a 1–200 character summary, a PII-masked chat summary of at most 500 characters, creation and update times, staff reply, and internal note. A refund-review ticket also records its SKU and amount.
- T3: Ticket statuses are `open`, `in_progress`, `waiting_on_customer`, `resolved`, and `closed`. Allowed moves are: open to in_progress, waiting_on_customer, or resolved; in_progress to waiting_on_customer or resolved; waiting_on_customer to in_progress or resolved; resolved to closed or in_progress; closed has no outgoing moves.
- T4: Handover reasons and their minimum priorities are: `not_found` normal, `asked_for_human` normal, `refund_review` high, `safety` urgent, `legal` high, `chat_flagged` high, and `tool_error` normal. Safety words are fire, smoke, spark, sparks, shock, burn, burnt, poison, poisoning, vomit, vomiting, sick, hospital, aag, dhuan, dhuaan, bimar, bimaar, and ulti. Legal or public-complaint words are lawyer, wakeel, court, police, legal, viral, social media, facebook, and tiktok. Detection is case-insensitive, uses whole words, and gives safety precedence over legal, then human-request detection.
- T5: A request for a person is detected case-insensitively despite extra spaces when the message contains `human`, `real person`, `talk to someone`, `talk to a person`, `customer care`, `manager`, `agent se baat`, `insaan se baat`, `kisi se baat`, or `banday se baat`.
- T6: Every new customer ticket is triaged for category, priority, language, order ID, summary, and whether a human is needed. Rule-derived priority is a floor: triage cannot lower the reason's minimum priority. Safety and legal/public-complaint rules take precedence. Triage failure does not lose a ticket; reason-based defaults are used.
- T7: A customer has at most one active (not resolved or closed) ticket per order, or one active ticket per reason when there is no order ID. A duplicate request adds an internal note and returns the existing ticket number.
- T8: Customer refund requests recheck all refund rules. Ineligible requests are refused without payment or a refund-review ticket. Eligible refunds of Rs 1,000 or less are paid immediately. Eligible refunds above Rs 1,000 are not paid and create a high-priority `refund_review` ticket containing the SKU and amount.
- T9: When handover creates or finds a ticket, the customer-facing reply includes its number and status and the promise: “Our team replies within 24 hours.”
- T10: Customers can view only their own ticket number, status, summary, and staff reply. Internal notes and other customers' tickets are never exposed.
- T11: Staff can list non-resolved/non-closed tickets with urgent priority first and oldest first within priority, inspect full ticket details, reply (which moves the ticket to `waiting_on_customer`), perform only allowed status changes, and approve or reject refund tickets. Approval rechecks every refund rule; if the refund is no longer eligible, nothing is paid and the reason is reported.
- T12: Ticket creation, ticket updates, escalations, refund payments, and refund-ticket creation use the required operational log events and include the customer ID. Logs never contain session tokens or API keys.
- T13: Customer-facing operations cannot approve refunds or change ticket statuses. Only the staff desk can perform those actions.

## 4. Acceptance criteria
- T1-a: Given a ticket and a refund are created in a configured database, when a new store and ticket desk open the same database, then both records and their identifiers remain available.
- T2-a: Given a ticket is created with valid data, when staff inspect it, then all required fields are present, chat summary PII is masked and at most 500 characters, and an invalid or overlong summary is rejected.
- T3-a: Given each status in the transition table, when every allowed move is attempted, then it succeeds; when a disallowed move or any move from `closed` is attempted, then it returns an error and leaves the status unchanged.
- T4-a: Given messages requesting help, human assistance, safety escalation, legal escalation, an eligible large refund, or an operational handover, when a ticket is created, then the ticket uses the matching reason and at least its specified priority.
- T4-b: Given a message with multiple handover triggers, when detection runs, then `safety` takes precedence over `legal`, and `legal` takes precedence over `asked_for_human`; safety and legal keywords match case-insensitively as whole words.
- T5-a: Given each listed human-request phrase in mixed case and with extra spaces, when handover detection runs, then it returns `asked_for_human`; unrelated text does not trigger that reason.
- T6-a: Given valid triage output, when a ticket is created, then its category, order ID, summary, and priority use the validated triage values subject to the reason minimum; language and needs-human are present in triage output without adding fields to the ticket contract.
- T6-b: Given triage raises an error or returns unusable fields, when ticket creation is requested, then a ticket is still created using safe reason-based defaults and no exception escapes.
- T7-a: Given the same customer submits another handover for the same order while a ticket is active, when the request is processed, then the same ticket number is returned and an internal note is added.
- T7-b: Given no order ID, when the same customer repeats the same reason while its ticket is active, then the existing ticket is reused; resolved/closed tickets, a different reason, or another customer receive a separate ticket.
- T8-a: Given an ineligible refund, when requested, then no payment and no refund-review ticket is created.
- T8-b: Given an eligible refund of Rs 1,000, when requested, then it is paid once and a refund number is returned.
- T8-c: Given an eligible refund above Rs 1,000, when requested, then no payment occurs and a high-priority refund ticket records the correct order, SKU, and amount.
- T9-a: Given a handover creates or reuses a ticket, when the customer receives the chat reply, then it includes the ticket number, current status, and exact 24-hour reply promise.
- T10-a: Given two customers have tickets, when either customer lists tickets, then only that customer's public ticket fields are returned and internal notes are absent.
- T11-a: Given open tickets have mixed priorities and creation times, when staff list the queue, then urgent tickets appear first and older tickets precede newer tickets within the same priority.
- T11-b: Given staff replies to a ticket, when the reply is saved, then the reply is visible to the customer and status becomes `waiting_on_customer`.
- T11-c: Given staff approves a refund ticket whose item remains eligible, when approval runs, then the refund is issued and the ticket is resolved.
- T11-d: Given staff approves a refund ticket whose item is no longer eligible, when approval runs, then no refund is issued, the eligibility reason is returned, and the ticket is not falsely marked paid.
- T11-e: Given staff rejects a refund ticket with a reason, when rejection runs, then the reason is saved as a staff reply and the ticket is resolved.
- T12-a: Given ticket creation, update, escalation, payment, and refund-ticket events occur, when logs are inspected, then the correct event names and customer IDs are present and secrets are absent.
- T13-a: Given a customer session calls customer-facing operations, when it attempts to approve a refund or change ticket status, then no staff-only action is available or performed.

## 5. Edge cases
- Empty, whitespace-only, or overlong ticket summaries are rejected without creating a partial ticket.
- Invalid categories, priorities, statuses, and order IDs are rejected with a clear error.
- A resolved or closed ticket is not reused as an active duplicate; a closed ticket cannot be reopened.
- Duplicate handovers must add notes without exposing internal notes in customer ticket listings.
- Priority ordering is urgent, high, normal, low; equal-priority tickets are ordered oldest first.
- Triage may omit or hallucinate an order ID; only a valid order ID supported by the customer message and authorized session may be attached.
- Refund approval must be safe to repeat and must not issue a second refund for an already-refunded item.
- A database or logging failure must not produce a success-shaped ticket or refund result.

## 6. Not included
- Real payment-provider integration, SMS, email, or WhatsApp notifications.
- Customer approval of refunds, status changes, or access to staff-only ticket notes.
- A staff web application or staff password workflow.
- New ticket-management endpoints beyond the customer ticket listing already defined for the backend.
- Changes to the Phase 1 staff copilot's refund approval behavior.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| None. | T1–T13 and the Phase 2 technical contract define the required behavior. |

## 8. Change log
- v1 (2026-12-22): first version based on Phase 2 Feature 6 rules T1–T13 and technical requirements.
