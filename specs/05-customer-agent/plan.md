# Plan: Customer agent and backend

- Spec: specs/05-customer-agent/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build the customer assistant from the existing customer data and store, with the logged-in customer supplied as request context rather than as a tool argument. Give the assistant the eight authorized customer tools, explicit help-and-order instructions, separate chat memory, and safe fallback behavior. Add a backend that creates and validates session tokens, applies customer and chat rate limits, and exposes the health, login, logout, chat, and ticket-list operations. Develop with the scripted chat model and TestClient so tests remain offline and never call the real model or vector service.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/customer_agent.py` | New | Loads customers, validates login, provides the eight customer tools, builds the customer assistant, and runs one message in a customer-and-chat thread. |
| `copilot/api.py` | New | Creates the backend application, session and request guards, CORS policy, and health, login, logout, chat, and ticket endpoints. |
| `tests/test_customer_agent.py` | New | Covers customer-agent tools, login context, memory separation, answer sources and ticket details with the scripted fake model. |
| `tests/test_backend_api.py` | New | Covers login, logout, authorization, chat responses, ticket listing, CORS and in-memory limits with TestClient. |
| `tests/fakes.py` | Changed only if needed | Supplies reusable scripted model, fake embeddings and in-memory dependencies for offline tests. |

## 3. Data
The session holds only a non-guessable token, the logged-in customer ID and the customer name. Protected chat memory is keyed by customer and chat ID, for example: C-101 plus chat-1. A chat response shape is:

```text
chat_id: chat-1
reply: QuickBasket help or tool result
sources: ["From: Refund policy"]
ticket: null, or {"ticket_id": "T-0001", "status": "open"}
```

Customer orders and tickets come from the existing store and ticket desk; API requests do not store or accept a customer ID for protected operations.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| Customer loading and login check | Customer data, customer ID and phone digits | Customer lookup or a success/failure login result | A1, A2, A3 |
| Customer tool set | Logged-in customer context, store, ticket desk and help search | Exactly eight customer tools | A4, A5, A7 |
| Customer agent builder | Scripted or real model, dependencies and logging path | Agent with customer context and separate per-chat memory | A5, A6, A12 |
| One-message chat runner | Agent, customer ID, chat ID and message | Reply, sources and optional ticket | A6, A9 |
| Backend application factory | Optional model, store, desk, search, customers and settings | Configured backend application | A8, A10, A11 |
| Login and logout operations | Credentials or authorization header | Session token or invalidated-session result | A1, A2, A10 |
| Chat operation | Valid token, chat ID and message | Chat response or safe status error | A9, A10, A11 |
| Ticket-list operation | Valid token | Only the session customer's ticket summaries | A7, A8 |
| Health operation | None | Service health response | A8 |

## 5. Screens
No web screen is part of this feature. The backend contract is exercised through HTTP requests, and the customer-facing reply behavior is checked through agent and endpoint tests.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_A1_customer_login_same_failure` | A1, A2 | `tests/test_backend_api.py` |
| `test_A2_logout_invalidates_token` | A2 | `tests/test_backend_api.py` |
| `test_A3_session_customer_context_not_message` | A3, A7 | `tests/test_customer_agent.py` |
| `test_A4_customer_agent_has_exactly_eight_tools` | A4 | `tests/test_customer_agent.py` |
| `test_A5_help_answer_uses_search_and_source` | A5 | `tests/test_customer_agent.py` |
| `test_A6_chat_memory_is_separate_by_customer_and_chat` | A6 | `tests/test_customer_agent.py` |
| `test_A7_other_customer_order_is_unknown` | A7 | `tests/test_customer_agent.py` |
| `test_A8_health_login_chat_and_tickets_endpoints` | A8, A9 | `tests/test_backend_api.py` |
| `test_A10_missing_or_invalid_token_is_401` | A10 | `tests/test_backend_api.py` |
| `test_A11_tool_or_help_error_returns_safe_ticket_offer` | A11 | `tests/test_customer_agent.py` |
| `test_A12_logs_include_customer_and_no_secrets` | A12 | `tests/test_customer_agent.py` |

## 7. Risks
| Risk | Detection |
|---|---|
| Tool context could accidentally accept a customer ID from the assistant or message. | Session-context tests verify the same customer's own data is used regardless of supplied text. |
| Chat memory could leak across customers or chats. | Tests run the same chat ID for two customers and different chat IDs for one customer. |
| The backend could crash on a broken tool or help search. | Error tests use failing fake dependencies and require a safe apology and ticket offer. |
| Browser requests could bypass the configured origin policy. | TestClient CORS and protected-endpoint checks verify the allowed origin behavior. |
| Secrets could reach logs or chat output. | Logging tests inspect emitted lines and replies for tokens and API keys. |
