# Tasks: Customer web chat

- Plan: specs/07-web-chat/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.
> Feature 7 depends on the Feature 5 API and Feature 6 ticket desk. Do not alter the legacy `frontend/` UI.

- [x] 1 (W1, W8): Add focused TestClient tests for the root page and same-origin assets. | Files: `tests/test_web_chat.py` | Done when: login HTML, JavaScript, and CSS are served successfully by the FastAPI app.
- [x] 2 (W1-W8): Add UI/API contract tests for the login, chat, sources, ticket, and control flows. | Files: `tests/test_web_chat.py` | Done when: offline fakes cover the required contract without calling a real model or vector service.
- [x] 3 (W3, W8): Add or update tests proving configured help search is used by normal backend startup while injected fakes and unavailable fallback remain supported. | Files: `tests/test_web_chat.py` | Done when: default setup and explicit test injection behave as specified without leaking keys.
- [x] 4 (W1, W7): Implement signed-out/login and logout views. | Files: `web/index.html`, `web/app.js` | Done when: valid login opens chat, failures are clear, and logout clears in-memory token and customer UI.
- [x] 5 (W2, W3, W4): Implement chat submission and answer rendering. | Files: `web/index.html`, `web/app.js` | Done when: pending requests show “Typing…”, disable Send, and display exact returned sources and ticket number/status under the relevant answer.
- [x] 6 (W5, W6): Implement My tickets, refresh, and Talk to a person. | Files: `web/index.html`, `web/app.js` | Done when: tickets show status/staff reply and human handover uses the existing chat API.
- [x] 7 (W7, W8): Implement New chat and responsive visual styling. | Files: `web/app.js`, `web/styles.css` | Done when: new chats use a fresh chat ID without logging out and the page works at 360 CSS pixels without horizontal scrolling.
- [x] 8 (W8): Serve the customer page and assets from FastAPI. | Files: `copilot/api.py` | Done when: the page and API share an origin and existing API auth/CORS behavior is unchanged.
- [x] 9 (W3, W8): Wire configured help search for regular backend startup. | Files: `copilot/api.py` | Done when: a configured help center can return sources, injected test fakes still work, and unavailable search remains a clear non-crashing fallback.
- [x] 10 (W1-W8): Add README startup and use instructions. | Files: `README.md` | Done when: environment setup, help-index build, backend start command, local URL, and staff-reply verification are documented without any secret values.
- [x] 11 (W1-W8): Run focused web/API tests and the full test suite. | Files: `tests/test_web_chat.py`, `tests/test_backend_api.py` | Done when: focused tests and `uv run pytest` pass.

## Try it: manual verification checklist

- [ ] Configure the local `.env` as documented, then run `uv run python -m copilot.cli rebuild-index` and `uv run uvicorn copilot.api:create_app --factory --reload`; open `http://localhost:8000/`.
- [ ] Sign in as fixture customer `C-101` using the fixture's last four phone digits (`4567`). Ask: “What are your delivery hours and delivery fee?” Verify the answer has its help-center source shown directly beneath it.
- [ ] Press “Talk to a person”. Verify the chat shows a ticket number, status, and 24-hour reply promise. In another terminal run `uv run python -m copilot.cli staff tickets`, then reply using the ticket number shown in the queue, for example `uv run python -m copilot.cli staff reply T-0001 "We are checking this for you."`. Refresh “My tickets” and verify the staff reply and status appear.
- [ ] Open browser DevTools → Sources. Confirm no API keys or secrets appear in the page or loaded assets. In Network, confirm web requests go only to this backend's `/api/...` endpoints.
- [ ] Set the viewport to 360 CSS pixels wide. Verify login, chat, “Talk to a person”, and “My tickets” remain usable without horizontal scrolling.
- [ ] Verify “New chat” clears the conversation but keeps the customer signed in; verify “Log out” returns to login and protected requests then require authentication.

- [ ] Last: set the spec status to Done after merge. | Done when: W1-W8 are implemented, verified, and merged. The current status is Checked.
