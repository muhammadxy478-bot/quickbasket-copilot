# Plan: Store tools and privacy

- Spec: specs/01-store-tools/spec.md

> A plan describes HOW to implement the approved rules. It does not add or change business rules.

## 1. Approach

Implement Feature 1 as isolated plain-Python modules with no LangChain agent, middleware, model creation, or network calls. `copilot/store.py` will load order and product JSON data, normalize order IDs, calculate refund eligibility, and own per-instance ticket/refund state. `copilot/safety.py` will provide PII masking and input classification utilities needed by the store privacy contract.

All work will be test-first. Store behavior tests will use real repository JSON plus temporary, explicit dates and temporary state. They will not call the network or require `.env`. `tests/fakes.py` will remain the isolated model-test dependency and will be used for setup-level agent compatibility only; it is not needed to test the plain store calculations.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `copilot/store.py` | New | Defines `normalize_order_id()` and `Store`, loads orders/products, performs lookups/searches/refund/ticket operations, and holds that store instance's tickets and refunds |
| `copilot/safety.py` | New | Defines `mask_pii(text)` and `check_input(text)` for Feature 1 privacy and the exact utility contracts |
| `copilot/config.py` | Existing; may only gain/verify `store_today()` | Supplies `STORE_TODAY` as text for the default store date; must not contain a model created by store code |
| `tests/test_store.py` | New | Tests R1 through R18, exact store outputs, edge cases, and store isolation |
| `tests/test_setup.py` | Existing | Keeps/extends setup verification for 25 orders, 20 products, fake-agent tool calls, and environment settings |
| `tests/fakes.py` | Existing; verify compatibility | Supplies `FakeChatModel` for setup-agent tests; no real model or network is used |
| `data/orders.json` | Existing, unchanged | Source of 25 made-up orders |
| `data/products.json` | Existing, unchanged | Source of 20 made-up products |
| `specs/01-store-tools/spec.md` | Existing, unchanged | Source specification and acceptance criteria |

No files in `copilot/` other than `store.py`, `safety.py`, and existing `config.py` are needed for this feature.

## 3. Architecture and data flow

1. `Store(data_dir="data", today=None)` loads `orders.json` and `products.json`.
2. The constructor obtains a text date by using `store_today()` when `today` is `None`.
3. Order lookup normalizes the supplied ID, finds the matching order, enriches item records with product name/category/line total, masks the phone, and masks PII in the delivery note.
4. Product search lowercases the query and each name/SKU, rejects empty search text, filters by name or SKU substring, and limits output to 5 records.
5. Refund checks normalize the order ID and SKU, verify delivery status, SKU presence, reason, category eligibility, delivery age, and prior refund state.
6. Refund issuance calls the same validation path again. It only creates a refund record and advances the per-store refund number after all checks pass.
7. Ticket creation validates summary length, category, priority, and normalized optional order ID. It only adds a ticket and advances the per-store ticket number after all checks pass.
8. `list_tickets()` and `list_refunds()` expose copies of the store-local state. No separate store instance shares either list or counter.

The store must not create or retain a LangChain chat model. The model passed to tests or future agent code belongs outside the Feature 1 store modules.

## 4. State and shapes

### Store instance state

- Orders and products loaded from JSON.
- Store today as text, parsed to a calendar date for refund calculations.
- Ticket list, initially empty.
- Refund list, initially empty.
- Ticket counter, initially 0.
- Refund counter, initially 0.

### Order lookup result

```text
{
  "order_id": "QB-1001",
  "customer_name": "Ayesha Siddiqui",
  "phone": "0300-*****67",
  "area": "Gulshan-e-Iqbal",
  "note": "",
  "status": "delivered",
  "placed_on": "2026-12-19",
  "delivered_on": "2026-12-20",
  "items": [
    {
      "sku": "F-102",
      "name": "Fresh milk (1 litre)",
      "category": "fresh",
      "qty": 2,
      "price": 260,
      "line_total": 520
    }
  ],
  "delivery_fee": 150,
  "total": 3020
}
```

Unknown order lookup is `None`.

### Refund and ticket results

- Refund check: `{"eligible": bool, "amount": int, "message": str}`
- Refund success: `{"ok": True, "refund_id": "RF-0001", "amount": int}`
- Refund refusal: `{"ok": False, "error": str}`
- Ticket success: `{"ok": True, "ticket_id": "T-0001"}`
- Ticket refusal: `{"ok": False, "error": str}`

## 5. Functions

| Function | Input | Output | Rules |
|---|---|---|---|
| `normalize_order_id(text)` | `text: str` | normalized ID or `None` | R1 |
| `mask_pii(text)` | `text: str` | masked text | R3 to R5 |
| `check_input(text)` | `text: str` | check result or `None` | Utility contract only; Feature 1 privacy scope, no guardrail flow |
| `Store(data_dir="data", today=None)` | folder path and optional date text | isolated store instance | R18 |
| `store.get_order(order_id)` | order ID in accepted form | masked order dict or `None` | R1 to R5 |
| `store.find_products(query)` | search text | up to 5 product dicts | R6 |
| `store.check_refund(order_id, sku, reason)` | order ID, SKU, and reason | eligibility dict | R7 to R13 |
| `store.issue_refund(order_id, sku, reason)` | order ID, SKU, and reason | success or refusal dict | R14 |
| `store.create_ticket(summary, category, priority, order_id=None)` | ticket fields | success or refusal dict | R15 to R17 |
| `store.list_tickets()` | none | ticket dict list | R17, R18 |
| `store.list_refunds()` | none | refund dict list | R14, R18 |

`store.issue_refund()` is the only issuance method that mutates refund state. `store.create_ticket()` is the only ticket creation method that mutates ticket state.

## 6. Validation and test strategy

Tests are written before implementation and are run with `uv run pytest`, with no real API key required.

### Setup tests

Keep the existing setup tests for:

- 25 orders load and 20 products load.
- `tests/fakes.py` `FakeChatModel` can call one tool inside `create_agent` and records model message lists.
- Environment-based settings and missing-key behavior.

Feature 1 does not require fake model responses for refund or ticket calculations. The setup test using `FakeChatModel` proves only the fake-model infrastructure and LangChain compatibility; store tests exercise plain methods directly.

### Store tests

Use `pytest` in `tests/test_store.py` with:

- The real 25-order and 20-product data for names, categories, and counts.
- Explicit `today="2026-12-21"` for refund boundaries.
- Separate store instances for isolation tests.
- Direct method calls for all public contracts.
- Parameterized tests for all reason/category combinations, normalized reason spellings, phone/CNIC/email/card patterns, and ticket fields.

Test names should follow the lead convention, for example `test_R11b_day_8_is_too_late`.

### Test-first rule mapping

- R1: normalization variants and malformed input.
- R2 to R5: exact order shape, unknown lookup, phone masking, note masking, and unchanged non-PII text.
- R6: name/SKU matching, casing, limit 5, and empty query.
- R7 to R14: delivery status, SKU, reason, category, refund windows, amount, duplicate refund, recheck-before-issue, and sequential numbers.
- R15 to R17: ticket length, category/priority/order validation, and sequential IDs.
- R18: independent state across two stores.

### Error and edge coverage

Tests should verify:

- Invalid and missing delivery dates do not permit refunds.
- Refused issuance and check calls do not add refund records or consume refund numbers.
- Duplicate refund attempts are refused.
- SKU matching is case-insensitive and restricted to the selected order.
- All PII supported patterns are replaced without altering unrelated text.
- Ticket refusal does not consume a ticket number.
- Ticket order IDs accept supported normalization but must exist.

No test calls a real model or makes a network request.

## 7. Risks

- A strict regex may miss an accepted PII or phone separator variant. Mitigation: parameterized masking tests cover supported formats and all occurrences.
- Reason normalization may accidentally accept unsupported text. Mitigation: normalize only underscore/space/dash and case, then allow only the six exact values.
- Refund age may be calculated incorrectly at day boundaries. Mitigation: test delivery day 0, day 1/2 for fresh, and day 7/8 for all other categories.
- Shared mutable state could make two stores leak refunds or tickets. Mitigation: initialize and test state as instance attributes, never module globals.
- One validation path may differ between check and issue. Mitigation: issuance invokes the same internal eligibility logic as check and revalidates immediately before mutation.
- Item category may be looked up from the wrong data source. Mitigation: derive the item category from the matched order item/product record and test category combinations.
- Masking order lookup could expose a full phone before masking. Mitigation: construct the output with the masked phone and test exact returned text.

## 8. Completion definition

Feature 1 is complete only when:

- Every R1 to R18 acceptance criterion has a focused passing test.
- `uv run pytest` passes.
- Exact public names, inputs, and output shapes match the technical contract.
- No PII pattern or full order phone is returned by order lookup or masking utilities.
- Refund and ticket IDs behave sequentially and refusal attempts do not consume numbers.
- Separate store instances have isolated in-memory state.
- No AI agent, real model, guardrail, or payment code has been added.
