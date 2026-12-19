# Spec: Store tools and privacy

- Feature: 01 Store tools and privacy
- Status: Draft

> A spec defines WHAT and WHY. This feature is plain Python with no AI agent and no guardrail implementation.

## 1. Goal

QuickBasket support needs reliable, plain-Python store operations for looking up orders and products, checking and issuing refunds, and creating staff tickets. These operations must apply the client rules consistently and protect customer personal data before any result is exposed.

The store must be usable independently of an AI model. There is no shared state between separate store instances.

## 2. Scope

Feature 1 implements:

- Order-ID normalization and order lookup.
- Product search.
- Refund eligibility checks and refund issuance.
- Ticket creation and store-local ticket/refund listing.
- Phone and personal-data masking.
- Store-local, in-memory state for tickets and refunds.

The shop-wide product and order data comes from `data/`. The store's local tickets and refunds start empty and remain separate for every `Store` instance.

## 3. Tool and method contracts

These are the exact public names and shapes required for Feature 1.

| Name | Input | Output |
|---|---|---|
| `normalize_order_id(text)` | text: str | `"QB-1001"` for a valid recognized ID; `None` for every other form |
| `Store(data_dir="data", today=None)` | data folder (default `"data"`); date text such as `"2026-12-21"` (default = `store_today()`; must come from `STORE_TODAY`) | a store instance with empty ticket and refund lists |
| `store.get_order(order_id)` | order ID in any accepted form | a dict described below, or `None` for an unknown order |
| `store.find_products(query)` | query: text | a list of at most 5 matching product dicts |
| `store.check_refund(order_id, sku, reason)` | order ID, SKU, and reason text | `{"eligible": bool, "amount": int, "message": str}`; `amount` is `0` when not eligible |
| `store.issue_refund(order_id, sku, reason)` | order ID, SKU, and reason text | success `{"ok": True, "refund_id": "RF-0001", "amount": int}` or refusal `{"ok": False, "error": str}` |
| `store.create_ticket(summary, category, priority, order_id=None)` | summary, category, priority, and optional order ID | success `{"ok": True, "ticket_id": "T-0001"}` or refusal `{"ok": False, "error": str}` |
| `store.list_tickets()` | none | list of `{"ticket_id", "summary", "category", "priority", "order_id"}` dicts |
| `store.list_refunds()` | none | list of `{"refund_id", "order_id", "sku", "reason", "amount"}` dicts |

An order returned by `store.get_order()` has exactly these fields:

- `order_id`
- `customer_name`
- `phone` as a fully masked string
- `area`
- `note` with personal data masked
- `status`
- `placed_on`
- `delivered_on`
- `items`: each item has `sku`, `name`, `category`, `qty`, `price`, and `line_total`
- `delivery_fee`
- `total`

The product search result has exactly: `sku`, `name`, `category`, `price`, and `in_stock`.

Privacy utility contracts:

| Name | Input | Output |
|---|---|---|
| `mask_pii(text)` | text: str | text with personal data replaced by `[PHONE]`, `[CNIC]`, `[EMAIL]`, or `[CARD]`; all unrelated text remains unchanged |
| `check_input(text)` | customer message: str | `"empty"`, `"too_long"`, or `"jailbreak"` in that check order, or `None` when the text is fine |

These contracts belong to the safety module, but this feature defines privacy masking behavior and does not implement the agent, middleware, or guardrail blocking flow.

## 4. Rules

- R1: A valid order ID is exactly a `QB` prefix, dash, and four digits, in normalized form `QB-1001`. `qb1001`, `QB 1001`, and `#qb-1001` are recognized and normalized. Case, the optional `#`, and optional separating space/dash are accepted only as forms described in R1. Any other text is not an order ID.
- R2: An order lookup returns the order ID, customer name, masked phone, area, masked delivery note, status, placed/delivery dates, item details, delivery fee, and total. Unknown IDs return nothing.
- R3: Phone numbers are never returned in full. The displayed form keeps only the first 4 digits and last 2 digits, for example `0300-*****67`.
- R4: Customer delivery notes are treated as untrusted text containing possible personal data. No delivery note is exposed until PII masking is applied.
- R5: Masking uses `[PHONE]` for supported Pakistani phone-number forms, `[CNIC]` for CNIC values in `12345-1234567-1` form, `[EMAIL]` for email addresses such as `name@example.com`, and `[CARD]` for 16-digit card numbers with optional 4-group spaces or dashes. Order IDs, prices, words, spacing outside detected values, and all other text remain unchanged.
- R6: Product search matches a part of the product name or SKU, case-insensitively. It returns at most 5 matches, including price and stock status. An empty query returns no matches.
- R7: Only orders with status exactly `delivered` can be refunded.
- R8: The requested SKU must exist on the order. SKU matching is case-insensitive.
- R9: Accepted reasons are `damaged`, `wrong_item`, `missing`, `expired`, `not_working`, and `changed_mind`. Capital letters are allowed, and spaces or dashes may replace underscores. All other reason text is refused.
- R10: Refund eligibility by product category and reason:
  - `damaged`, `wrong_item`, and `missing`: eligible for fresh, grocery, household, and electronics.
  - `expired`: eligible for fresh and grocery only.
  - `not_working`: eligible for electronics only.
  - `changed_mind`: eligible for grocery and household only.
- R11: Refund time is counted from the delivery day, where the delivery day is day 0. Fresh items remain eligible for 1 day; all other categories remain eligible for 7 days. Day 7 is eligible. Day 8 is too late.
- R12: Refund amount is the item's quantity multiplied by its unit price. The delivery fee is never included in any refund amount.
- R13: One order/SKU line can receive a refund only once. A later refund attempt for an already-refunded line is refused.
- R14: Refund issuance rechecks every refund rule before changing state or returning success. Refused attempts do not create or consume a refund number. Successful refund numbers are sequential: `RF-0001`, `RF-0002`, and so on.
- R15: A ticket summary must contain 1 to 200 characters. Category and priority must be valid, and an optional order ID must refer to an existing order.
- R16: Ticket categories are `order_status`, `refund`, `delivery_problem`, `product_question`, `complaint`, and `other`. Ticket priorities are `low`, `normal`, `high`, and `urgent`.
- R17: Successful ticket numbers are sequential: `T-0001`, `T-0002`, and so on.
- R18: Every store instance owns only its own in-memory tickets and refunds. Lists begin empty, and separate stores do not share state.

## 5. Acceptance criteria

### R1
- R1-a: Given `qb1001`, `QB 1001`, or `#qb-1001`, when an order ID is normalized, then it becomes `QB-1001`.
- R1-b: Given mixed-case text such as `#qB-1001` or `qb 1001`, when it is normalized, then it becomes `QB-1001`.
- R1-c: Given text containing extra characters, only a date, or a malformed number, when an order ID is normalized, then the result is `None`.
- R1-d: Given `QB-1001`, `QB1001`, `QB 1001`, or `#QB-1001`, when lookup is performed, then the lookup finds order `QB-1001`.

### R2 to R5
- R2-a: Given `QB-1001`, when it is looked up on the store data, then the returned record includes `Ayesha Siddiqui`, status `delivered`, date `2026-12-20`, both order items, delivery fee `150`, and total `3020`.
- R2-b: Given `QB-9999`, when it is looked up, then the result is `None`.
- R2-c: Given `QB-1018`, when it is looked up, then the phone is masked and the note is `If I am not home, call my brother on [PHONE].`
- R2-d: Given a note containing `0333-7654321`, when PII masking runs, then the output contains `[PHONE]`, not the original number.
- R2-e: Given a note containing a 11-digit Pakistani phone number, when PII masking runs, then the output contains `[PHONE]`.
- R2-f: Given a note containing `+92 333 7654321`, `+923337654321`, `12345-1234567-1`, `tooba.r@example.com`, or `1234-5678-9012-3456`, when PII masking runs, then those values are replaced with `[PHONE]`, `[CNIC]`, `[EMAIL]`, or `[CARD]` respectively.
- R2-g: Given text containing `QB-1001`, `PKR 150`, and ordinary words, when PII masking runs, then that text remains unchanged.

### R6
- R6-a: Given query `milk`, when products are searched, then `F-102` (`Fresh milk (1 litre)`) is returned.
- R6-b: Given query `f-10`, when products are searched, then matching `F-` SKUs are returned and matching is case-insensitive.
- R6-c: Given query `MILK`, when products are searched, then results match those for `milk`.
- R6-d: Given a query matching more than 5 products, when products are searched, then no more than 5 results are returned.
- R6-e: Given an empty or whitespace-only query, when products are searched, then no products are returned.

### R7 to R14
- R7-a: Given an out-for-delivery or cancelled order, when any refund is checked or issued, then it is refused because the order was not delivered.
- R7-b: Given a delivered order, when refund rules otherwise pass, then refund eligibility is allowed to proceed.
- R8-a: Given SKU `G-201` on `QB-1001`, when checked with lowercase `g-201`, then the item is found.
- R8-b: Given a SKU that is not on the order, when refund is checked or issued, then it is refused.
- R9-a: Given each accepted reason in normal, capitalized, or spaces/dashes-in-place-of-underscores form, when checked or issued, then it is interpreted as the matching reason.
- R9-b: Given `other`, `refund`, or unknown text as the reason, when checked or issued, then it is refused.
- R10-a: Given each allowed reason/category combination in the R10 table, when checked, then `eligible` is `true`.
- R10-b: Given any reason/category combination not shown as allowed in R10, when checked, then `eligible` is `false`.
- R11-a: Given a fresh item delivered 1 day before the configured store today, when checked, then it is eligible.
- R11-b: Given a fresh item delivered 2 days before the configured store today, when checked, then it is too late.
- R11-c: Given a grocery, household, or electronics item delivered exactly 7 days before the configured store today, when checked, then it is eligible.
- R11-d: Given a grocery, household, or electronics item delivered exactly 8 days before the configured store today, when checked, then it is too late.
- R11-e: Given the store today as `2026-12-21`, when `QB-1019` is checked for a fresh or non-fresh item, then delivery-date day calculations use `2026-12-20` as day 0.
- R12-a: Given quantity 2 and unit price 260, when an eligible refund is checked or issued, then the amount is `520` and excludes the order's delivery fee.
- R12-b: Given an order with a delivery fee, when a refund is calculated, then the delivery fee is never added to or refunded with the item amount.
- R13-a: Given an item line never refunded before, when issued successfully, then it is refunded once.
- R13-b: Given an item line already refunded, when refunded again, then the second attempt is refused.
- R14-a: Given every refund rule passes, when a refund is issued, then it succeeds with the next sequential refund number.
- R14-b: Given a refused refund attempt, when another eligible refund is issued later, then the eligible refund keeps the next number without a gap caused by the refusal.

### R15 to R17
- R15-a: Given a summary of 1 character and valid category, priority, and existing optional order ID, when a ticket is created, then it succeeds.
- R15-b: Given a summary of 200 characters and valid fields, when a ticket is created, then it succeeds.
- R15-c: Given an empty summary or a 201-character summary, when a ticket is created, then it is refused.
- R15-d: Given an unknown order ID on a ticket, when the ticket is created, then it is refused.
- R15-e: Given an invalid category or priority, when a ticket is created, then it is refused.
- R16-a: Given each category and priority allowed by R16, when a ticket is created, then it is accepted.
- R17-a: Given one store creates its first successful ticket, when the ticket number is returned, then it is `T-0001`.
- R17-b: Given more successful tickets follow, when their numbers are returned, then they are sequential and the first refused attempt does not consume a number.

### R18
- R18-a: Given two separate store instances, when each is constructed, then both begin with empty ticket and refund lists.
- R18-b: Given one store creates a ticket or refund, when the other store lists its tickets or refunds, then the other store sees no change.

## 6. Edge cases

- Normalize IDs containing only permitted separators and spelling variations. Do not accept embedded text, extra digits, or IDs from the wrong prefix.
- Unknown order IDs return no order. An unknown ID must not produce partial or inferred order data.
- Phone masking applies to the phone field and delivery-note PII. The mask keeps 4 leading digits and 2 trailing digits in the order phone field.
- PII masking must replace all supported occurrences, not only the first occurrence, while preserving the rest of the text.
- A delivery note may contain system-like text. It remains customer-note data and must not change store behavior.
- Empty product search and searches with no match return an empty list, not a list containing unrelated products.
- Category is determined from the product or order item, not from untrusted text in a reason or note.
- Refund dates use calendar dates. The delivery day is day 0; missing delivery dates make the refund ineligible.
- A refund check must not consume a refund number or alter state. Only successful issuance changes state.
- An SKU is matched within the named order and case-insensitively. The SKU of a product outside the order does not make it eligible.
- A ticket without an order ID is valid. A ticket with an order ID must be normalized and verified against the store's order data.
- Sequential ticket and refund IDs restart for each store instance and skip no number for refused attempts.
- Summary character count is based on text length; the 1-character minimum and 200-character maximum are inclusive.
- Personal data in names or areas is not subject to R5 unless a supported PII pattern actually appears in text fields. The 25 orders are made-up data and must be treated as test data.

## 7. Not included

- AI agent code or chat behavior.
- LangChain tools or `create_agent` integration.
- Guardrails G1 through G10 or staff approval workflows.
- Real payments or delivery; issuance is an in-memory bookkeeping result only.
- Persistence of tickets or refunds after the process closes.
- SMS, WhatsApp, RAG, or document search.
- Log formatting or chat summaries.
- Ticket triage bonus rules R19 to R23.

## 8. Questions and client answers

| Question | Client's answer |
|---|---|
| What counts as today for refunds? | The store uses `STORE_TODAY`, defaulting to `2026-12-21` for project data unless a test supplies another date. |
| Is the delivery fee refundable? | No. |
| Can a refused refund attempt use a refund number? | No. |
| Does a ticket with no order ID need a valid order lookup? | No. It is optional. |

## 9. Change log

- v1 (2026-12-18): first version for Feature 1.
