# Plan: Customer web chat

- Spec: specs/07-web-chat/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

Add a small, same-origin customer page in `web/` and serve it from the existing FastAPI application without changing the existing `frontend/` storefront/staff UI. Use the existing login, chat, logout, and ticket-list endpoints; keep the token in JavaScript memory only. The “Talk to a person” control will submit a phrase recognized by existing handover detection, rather than adding a customer or staff API route.

Before the manual source check can work, make default API startup construct the configured help search when settings are available. The current API otherwise selects an unavailable-search fallback when no search object is injected. Preserve that fallback and clear user-facing behavior when the configured help service cannot be initialized; tests will continue injecting offline fakes.

Keep the page dependency-free: no API keys, provider calls, external scripts, stylesheets, fonts, or persistent browser token storage. Add focused TestClient checks for the served page/assets and retain the existing API tests for auth and ticket behavior. Update README run instructions to configure the environment, build the help index, start the backend, and open the page.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `web/index.html` | New | Semantic login, chat, source, ticket, and control views. |
| `web/app.js` | New | Calls only same-origin backend endpoints; handles in-memory bearer token, chat IDs, pending state, sources, tickets, handover, new chat, and logout. |
| `web/styles.css` | New | Clean responsive layout and phone-width controls. |
| `copilot/api.py` | Changed | Serves the `web/` page/assets from the backend origin and initializes configured `HelpSearch` for normal startup while retaining injected test doubles and the unavailable fallback. Preserve existing API routes and security behavior. |
| `README.md` | Changed | Documents required local configuration, help-index build, backend command, and browser URL. No key values are added. |
| `tests/test_web_chat.py` | New | Uses FastAPI `TestClient` with fake backend dependencies to verify the page/assets are served, required UI contract is present, and no secret is exposed. |
| `tests/test_backend_api.py` | Changed if needed | Adds regression coverage for API serving/startup integration while preserving existing auth, CORS, and ticket contract tests. |

The existing `frontend/` files implement a broader, legacy storefront/staff UI with different API paths. Do not edit or reuse them for this customer chat.

## 3. Request flow

| User action | Backend request |
|---|---|
| Sign in | `POST /api/login` with `customer_id` and `last4`; retain returned token only in memory. |
| Send message | `POST /api/chat` with `chat_id` and `message`, plus bearer token; render reply, its returned sources, and ticket if present. |
| Talk to a person | Same chat endpoint with an explicit human-request phrase; backend handover detection creates or reuses the ticket. |
| Open/refresh My tickets | `GET /api/tickets` with bearer token; render only the returned customer-safe projection. |
| Log out | `POST /api/logout` with bearer token; clear token and all customer state even when the network request fails. |
| New chat | No backend request; generate a new chat ID and clear only the displayed conversation. |

## 4. Test plan

| Test name | Checks criterion | Test file |
|---|---|---|
| `test_W1_login_page_is_served` | Login form is served at the backend origin | `tests/test_web_chat.py` |
| `test_W2_W3_chat_controls_and_sources_are_available` | Chat UI includes pending state and source presentation | `tests/test_web_chat.py` |
| `test_W4_W5_ticket_view_uses_customer_ticket_contract` | Ticket number/status and My tickets view are supported | `tests/test_web_chat.py` |
| `test_W8_assets_have_no_secret_or_external_dependency` | Assets do not expose configured secret sentinels or call third-party services | `tests/test_web_chat.py` |
| `test_W8_static_assets_are_served_from_same_origin` | HTML, JavaScript, and CSS load from backend paths | `tests/test_web_chat.py` |
| Existing login/chat/logout/ticket tests | Bearer auth, 401, CORS, handover, privacy, and ticket behavior remain compatible | `tests/test_backend_api.py` |

Manual browser verification uses the checklist in `tasks.md`, including the C-101 help-source flow, staff reply visibility, DevTools secret check, and narrow viewport.

## 5. Risks and safeguards

- Default `create_app()` currently uses `_UnavailableSearch` when `search` is omitted. Initialize it using existing settings/configuration and `HelpSearch`; do not expose credentials to the browser. Keep injected search fakes usable in tests.
- Serve the new customer page without changing protected API paths, Swagger docs, or Feature 5 authentication/CORS behavior.
- Keep bearer tokens out of URLs, logs, DOM text, local storage, and session storage. Add the header only to protected backend API calls.
- Render all user, assistant, source, and staff-reply text as text, not executable HTML.
- The staff desk and browser must use the same configured database path during “Try it” verification.
- No new package is planned. Use existing FastAPI, pytest, and TestClient dependencies.
