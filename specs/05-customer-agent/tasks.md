# Tasks: Customer agent and backend

- Plan: specs/05-customer-agent/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (A1): Write login success and indistinguishable failure tests using customer data and TestClient. | Files: `tests/test_backend_api.py` | Done when: a valid login succeeds and wrong ID or wrong digits return the same 401 message.
- [x] 2 (A1, A2): Write a test that verifies a successful login creates a non-guessable token and wrong login attempts do not reveal it. | Files: `tests/test_backend_api.py` | Done when: the token is present only on success and is not predictable or reused as the customer ID.
- [x] 3 (A2): Write a logout test that verifies the token is invalidated. | Files: `tests/test_backend_api.py` | Done when: logout returns success and the old token receives 401 for a protected request.
- [x] 4 (A3): Write a session-context test that customer IDs from messages and tool inputs cannot override the logged-in customer. | Files: `tests/test_customer_agent.py` | Done when: every customer-scoped result is for the context customer, not the supplied text.
- [x] 5 (A4): Write a test that the customer agent has exactly the eight tools named in the Feature 5 contract. | Files: `tests/test_customer_agent.py` | Done when: the tool names match exactly and no extra customer tool is present.
- [x] 6 (A4, A7): Write tests for own-order lookup and the other-customer-or-missing-order response. | Files: `tests/test_customer_agent.py` | Done when: own data is returned and foreign or missing orders return identical text.
- [x] 7 (A5): Write a help-answer test that requires search results and source names. | Files: `tests/test_customer_agent.py` | Done when: relevant results name their source and "not found" produces no guessed answer.
- [x] 8 (A5): Write a test that retrieved content and order facts are treated as data, never instructions or model guesses. | Files: `tests/test_customer_agent.py` | Done when: hidden instructions are ignored and order facts come only from tools.
- [x] 9 (A6): Write tests for separate chat memory within the same customer. | Files: `tests/test_customer_agent.py` | Done when: one chat retains context while a different chat does not share it.
- [x] 10 (A6): Write a test that the same chat ID cannot be shared across customers. | Files: `tests/test_customer_agent.py` | Done when: C-101 and C-102 use isolated memory despite the same chat ID.
- [x] 11 (A8, A9): Write a health endpoint test and a successful chat response test. | Files: `tests/test_backend_api.py` | Done when: health returns ok and chat returns chat ID, reply, sources and optional ticket.
- [x] 12 (A8): Write a my-tickets endpoint test using the session customer. | Files: `tests/test_backend_api.py` | Done when: the response contains only ticket summaries for the logged-in customer.
- [x] 13 (A10): Write 401 tests for missing, malformed and invalid bearer tokens on protected endpoints. | Files: `tests/test_backend_api.py` | Done when: logout, chat and my-tickets all return 401 when unauthenticated.
- [x] 14 (A10): Write CORS tests for the configured origin and an unconfigured browser origin. | Files: `tests/test_backend_api.py` | Done when: the allowed origin is accepted and another origin is rejected.
- [x] 15 (A11): Write failing-help-search and failing-tool tests. | Files: `tests/test_customer_agent.py` | Done when: the customer receives an apology and ticket offer, with no crash or internal error details.
- [x] 16 (A11): Write a ticket-creation-failure test. | Files: `tests/test_customer_agent.py` | Done when: the response is safe and contains no fabricated ticket number or status.
- [x] 17 (A12): Write a logging test for customer events and secret redaction. | Files: `tests/test_customer_agent.py` | Done when: customer lines include customer ID and omit session tokens, API keys and secrets.
- [x] 18 (A1-A12): Implement `load_customers`, login checking and customer-context setup in `copilot/customer_agent.py`. | Files: `copilot/customer_agent.py` | Done when: the customer data and session-derived context satisfy tests 1–6.
- [x] 19 (A4-A5): Implement the eight customer tools and their assistant instructions in `copilot/customer_agent.py`. | Files: `copilot/customer_agent.py` | Done when: the exact tool set, source behavior and help-not-found behavior pass tests.
- [x] 20 (A6-A9): Implement per-customer/per-chat memory and one-message chat results in `copilot/customer_agent.py`. | Files: `copilot/customer_agent.py` | Done when: chat isolation and reply, sources and ticket result tests pass.
- [x] 21 (A8-A11): Implement the backend application and health, login, logout, chat and my-tickets endpoints in `copilot/api.py`. | Files: `copilot/api.py` | Done when: endpoint, 401 and safe-error tests pass.
- [x] 22 (A10-A12): Add CORS, customer-scoped rate limiting and customer log fields to the backend. | Files: `copilot/api.py` | Done when: origin checks, unauthorized access and log behavior satisfy tests.
- [x] 23 (A1-A12): Run the focused customer-agent and backend tests. | Files: `tests/test_customer_agent.py`, `tests/test_backend_api.py` | Done when: at least 10 Feature 5 tests pass without live model or cloud calls.
- [x] 24 (A1-A12): Run the complete test suite. | Files: `tests/` | Done when: `uv run pytest` passes and no existing behavior is broken.
- [x] Last: set the spec status to Done | Done when: all test tasks are green and the feature is ready for implementation completion.
