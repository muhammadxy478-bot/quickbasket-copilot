# Spec: Customer web chat

- Feature: 07 Customer web chat
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal

Give QuickBasket customers a clean, phone-friendly website where they can sign in with their existing customer ID and phone digits, chat with the customer assistant, see trusted help sources and ticket updates, and ask staff to take over.

## 2. User stories

- As a customer, I want to sign in and get clear feedback if my details are wrong, so I can access my own support chat.
- As a customer, I want to see when the assistant is responding and where its help answers came from, so I know what to expect and can verify policy information.
- As a customer, I want to create a fresh chat, ask for a person, see my tickets and staff replies, and log out, so I can control my support session.
- As a customer using a phone, I want the page and controls to fit a narrow screen without horizontal scrolling.

## 3. Rules

- W1: The signed-out view asks for customer ID and the last four phone digits. It shows a clear login failure message and does not reveal whether the ID or digits were wrong.
- W2: After login, the chat shows the conversation, a message field, and a Send button. While a request is pending, show “Typing…” and disable sending another message until it completes.
- W3: Show the source names returned for each assistant answer directly beneath that answer. Do not invent, infer, or substitute source names.
- W4: When a response includes a ticket, show its ticket number and status in the conversation. Preserve the backend's 24-hour reply promise in the reply.
- W5: “My tickets” loads the signed-in customer's tickets and shows each ticket number, status, summary, and staff reply when present. Refresh the list when opened and provide a way to refresh it after staff changes a ticket.
- W6: “Talk to a person” sends a customer message that the existing backend recognizes as a human handover. The backend remains responsible for creating/reusing the `asked_for_human` ticket and returning its number and status.
- W7: “New chat” clears the displayed conversation and starts a fresh chat ID without logging the customer out. “Log out” calls the backend logout endpoint, clears the in-memory session token and customer-specific UI, and returns to the login view.
- W8: The web page contains no API keys or other backend secrets and makes requests only to this project's backend. Keep the bearer session token in memory only, not browser storage. The page works at phone width (360 CSS pixels) without horizontal overflow.
- Serve the chat on the same origin as the backend; do not require a separate frontend host or weaken the existing API authentication, CORS, customer isolation, or ticket privacy rules.
- Use the Phase 2 API contract: login uses `customer_id` and `last4`; protected chat, logout, and ticket-list requests use `Authorization: Bearer <token>`; chat uses `chat_id` and `message`; ticket listing uses the session customer.
- Use the backend's `sources` and `ticket` response fields. Do not make calls from the page to Gemini, Qdrant, or any third-party service.
- Do not expose internal ticket notes, refund internals, or another customer's data in the UI.

## 4. Acceptance criteria

- W1-a: Given invalid login details, when the customer submits them, then the page displays a useful error without distinguishing an unknown customer ID from incorrect digits.
- W1-b: Given valid fixture credentials, when the customer logs in, then the chat view opens with the returned customer name and a valid backend session.
- W2-a: Given a message is submitted, when the backend is processing it, then “Typing…” is visible and Send is disabled; when the request finishes or fails, both return to their usable state.
- W2-b: Given an assistant reply arrives, when it is added to the conversation, then the message and any associated content remain readable and controls are keyboard-operable.
- W3-a: Given a reply contains source names, when it is rendered, then those exact names appear beneath that reply and remain associated with it.
- W4-a: Given chat returns a ticket, when the answer is displayed, then its ticket number and status are visible to the customer.
- W5-a: Given the customer opens “My tickets”, when the ticket endpoint responds, then only the session customer's permitted ticket fields are rendered, including a staff reply when one exists.
- W5-b: Given staff replies using the terminal desk, when the customer refreshes “My tickets”, then the new staff reply and updated status appear.
- W6-a: Given the customer presses “Talk to a person”, when the chat request completes, then the backend has received a human-handover message and the customer sees the resulting ticket number and status.
- W7-a: Given a customer with an active session starts a new chat, when the new conversation is shown, then the customer remains logged in but messages and sources from the prior chat are not shown in the new chat.
- W7-b: Given a customer logs out, when logout completes, then the UI forgets the token and customer data and protected requests require a new login.
- W8-a: Given the page and its loaded assets are inspected in browser DevTools, then no provider key or backend secret is present and network requests are limited to this backend.
- W8-b: Given a 360 CSS pixel-wide viewport, when login, chat, and “My tickets” are used, then the layout and controls fit without horizontal scrolling.
- W8-c: Existing API authentication, 401 behavior, CORS, chat response shape, customer isolation, and ticket privacy remain intact.

## 5. Edge cases

- The backend may reject a request, be unreachable, or return malformed content. Show a clear, non-sensitive message and restore usable controls; do not display raw HTML or secrets.
- A chat answer may have no sources or no ticket. Render only fields that the backend actually returns, without fake citations or ticket numbers.
- A ticket may not have a staff reply yet. Show a clear waiting state rather than a blank or fabricated reply.
- Repeated clicks on Send or “Talk to a person” while a request is pending must not submit duplicate requests.
- Starting a new chat must not clear the authenticated session; logging out must clear all customer-specific UI state.

## 6. Not included

- Staff web desk, staff login, refund approval, or ticket status changes from the customer page.
- New customer-facing backend capabilities beyond serving the page and existing Phase 2 APIs.
- Streaming responses, external hosting, third-party analytics, or external frontend assets.
- Persistent browser storage of session tokens or customer chat state.

## 7. Questions and client answers

| Question | Client's answer |
|---|---|
| None. | W1–W8 in the Phase 2 brief define the required customer web chat. |

## 8. Change log

- v1 (2026-12-23): first version based on Phase 2 Feature 7 rules W1–W8 and the requested “Try it” checks.
