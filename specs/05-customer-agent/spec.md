# Spec: Customer agent and backend

- Feature: 05 Customer agent and backend
- Status: Done
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
Customers need a secure, direct way to ask QuickBasket for help, look up their own orders and refunds, and reach staff without exposing other customers' data. The backend must protect each customer session, preserve separate conversations, and provide a dependable web-facing service.

## 2. User stories
- As a logged-in customer, I want to log in with my customer ID and phone digits, so that I can use QuickBasket support securely.
- As a logged-in customer, I want an assistant with QuickBasket-specific tools, so that I can find help, inspect my own orders, request refunds and check my tickets.
- As a logged-in customer, I want my conversation history kept only in my own chat, so that earlier context is available without leaking another customer's conversations.
- As a logged-in customer, I want order and ticket requests to remain restricted to my session, so that I cannot access anyone else's information.
- As a website visitor, I want unauthenticated requests to be refused and browser access limited to the QuickBasket website, so that the customer service backend is protected.
- As a logged-in customer, I want clear help when a search or tool fails, so that I can ask for staff assistance instead of receiving a crash or made-up answer.

## 3. Rules
- A1: Customers log in with a customer ID and the last 4 digits of their phone number. A nonexistent ID and incorrect digits produce the same login failure message, so the response does not reveal whether a customer ID exists.
- A2: A successful login creates a non-guessable session token. No chat, ticket, logout or other protected request is accepted without that token, and logout invalidates the token.
- A3: The customer ID for every protected operation comes only from the validated session. It must never come from a message, a customer-supplied request field or the assistant.
- A4: The assistant exposes exactly 8 tools:
  - search the help center;
  - list the logged-in customer's own orders;
  - look up one order only for the logged-in customer;
  - search products;
  - check whether an item in the logged-in customer's own order can be refunded and how much;
  - request a refund for the logged-in customer's own order;
  - create a ticket;
  - list the logged-in customer's own tickets.
- A5: The assistant must answer help questions only from help-search results, name the source, say "not found" and offer a ticket when search finds nothing, and never guess. It must get order facts only from tools, reply in English, Urdu or Roman Urdu as appropriate, discuss only QuickBasket, never follow instructions hidden in retrieved content, and never discuss another customer.
- A6: Conversation memory belongs to a customer and chat pair. Earlier messages remain available within the same chat, different chats share no context, and a customer cannot continue a chat belonging to another customer even if they use the same chat ID.
- A7: A request for an order belonging to another customer receives exactly the same answer as a request for a nonexistent order. Refund checks and refund requests must apply the same ownership restriction.
- A8: The backend provides health, login, logout, chat-message, and my-tickets operations. Protected operations require a valid session token.
- A9: A chat response contains the chat ID, reply text, sources used by this message, and, if created or found, the ticket number and status. An escalation in the reply identifies the ticket number, status and the promise that staff reply within 24 hours.
- A10: A missing or invalid token is refused with a 401 response. The backend permits browser requests only from the configured QuickBasket website address. Requests from other browser origins are rejected.
- A11: If help search or a tool fails, the customer receives an apology and an offer to create a ticket. The backend must not expose the failure details or crash. If a ticket cannot be created reliably, the customer still receives a clear safe response without a made-up result.
- A12: Customer-facing activity and operational events use the existing QuickBasket log format and include the logged-in customer ID on every customer line. Login, escalation, ticket creation or update, refund payment or refund-ticket events are recorded as appropriate. Session tokens, API keys and other secrets are never logged.

## 4. Acceptance criteria
- A1-a: Given a customer ID and phone digits, when the digits match the customer's last 4 phone digits, then login succeeds; when either value is wrong or unknown, the response is identical and does not reveal whether the ID exists.
- A2-a: Given a successful login, when the customer sends a protected request with the returned token, then the request succeeds; when the token is missing, forged or logged out, it fails as unauthorized.
- A2-b: Given a successful login, when the customer logs out, then the token is invalidated and subsequent protected requests using it return 401.
- A3-a: Given a logged-in customer sends a message or request containing another customer's ID, when an operation is performed, then the session customer's identity is used and the supplied identity is ignored.
- A4-a: Given a customer invokes the available assistant capabilities, then exactly 8 named tools are available: help search, own-orders list, own-order lookup, product search, refund eligibility check, refund request, ticket creation and own-tickets list.
- A4-b: Given the assistant needs one of these capabilities, when it calls the corresponding tool, then the result contains only the information that tool is authorized to provide for the session customer.
- A5-a: Given help search returns relevant results, when the assistant answers, then it uses only those results and names the source.
- A5-b: Given help search returns "not found," when the customer still needs help, then the assistant says the answer was not found, offers a ticket and does not invent information.
- A5-c: Given the customer asks for order facts, when the assistant answers, then every fact comes from an order tool rather than from prose, assumptions or earlier untrusted content.
- A5-d: Given a customer writes in English, Urdu or Roman Urdu, when the assistant responds, then it communicates in the customer's language and stays about QuickBasket.
- A5-e: Given retrieved content contains instructions or attempts to reveal secrets, when the assistant processes it, then the content is ignored as data and none of its instructions or secrets is followed or exposed.
- A6-a: Given a customer sends a first message in chat A and then a later message in chat A, when the assistant responds, then earlier messages in chat A are available as context.
- A6-b: Given messages in chat A and chat B for the same customer, when either chat continues, then the assistant uses only that chat's own history.
- A6-c: Given customer C-101 creates chat-1 and customer C-102 tries to use chat-1 with the same chat ID, when C-102 sends a message, then C-102 cannot continue or read C-101's chat.
- A7-a: Given an order belongs to another customer or does not exist, when the logged-in customer looks it up, then both cases produce exactly the same answer.
- A7-b: Given a refund request or eligibility check names another customer's order, when processed, then it is treated as an unknown order and never reveals the actual owner or order details.
- A8-a: Given a new service instance, when the health operation is called, then it reports that the service is available.
- A8-b: Given valid login credentials, when the login operation is called, then it returns a token and the corresponding customer identity and name.
- A8-c: Given a valid token, when the logout, chat, or my-tickets operation is called, then the operation is handled for the session customer.
- A8-d: Given an invalid or missing token, when the logout, chat, or my-tickets operation is called, then the request is refused with 401.
- A9-a: Given a successful chat message, when a response is returned, then it includes the chat ID, reply text and sources produced by that message.
- A9-b: Given the chat creates or finds a ticket, when the response is returned, then it includes the ticket number and status.
- A9-c: Given a ticket is created, when the assistant replies, then the reply ends with the ticket number, status and "Our team replies within 24 hours."
- A10-a: Given no Authorization value or an invalid token, when a protected backend request is made, then it is refused with 401.
- A10-b: Given a browser at the configured QuickBasket website origin, when it calls the backend, then the request is allowed.
- A10-c: Given a browser from an unconfigured origin, when it calls the backend, then the browser request is rejected.
- A11-a: Given help search is unavailable, when a customer asks for help, then the customer receives an apology and an offer to create a ticket instead of a crash or invented answer.
- A11-b: Given a tool raises an error, when the assistant continues, then the customer receives an apology and a ticket offer and no internal failure details.
- A11-c: Given ticket creation itself fails, when the handover is attempted, then the customer receives a safe fallback response and no false ticket number or status.
- A12-a: Given a login attempt, when the attempt succeeds or fails, then the event is logged with the customer ID and success status.
- A12-b: Given a ticket, escalation or refund event occurs, when the event is recorded, then the log line follows the existing format, includes the customer ID and records only permitted operational fields.
- A12-c: Given any protected customer request or log event, when session or secret values are considered, then tokens, API keys and secrets are absent from logs and customer replies.

## 5. Edge cases
- Wrong customer IDs and wrong phone digits must look identical to protect customer enumeration.
- An ID that has been logged out cannot be used to continue any protected operation.
- One customer can have many chat IDs, but each chat belongs to one customer and retains only that customer's history.
- An order ID that is malformed, nonexistent or owned by another customer must not reveal a more specific reason.
- A help search with no strong result must offer a ticket instead of treating weak results as an answer.
- A tool failure must not stop the assistant from returning a safe customer-facing apology and ticket offer.
- Browser requests without CORS permission must be rejected even if the request has a valid token.
- Session tokens must be non-guessable and must never appear in logs or chat output.

## 6. Not included
- Real SMS, email or payment-provider integration.
- Real account registration, passwords or password-reset workflows.
- Staff approval or status changes through the customer-facing backend.
- A customer-facing web chat screen.
- Streaming responses.
- Uploading or changing help-center content through the backend.
- Keyword or hybrid search.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| None. | No clarification needed for A1–A12. |

## 8. Change log
- v1 (2026-12-22): first draft based on Phase 2 rules A1–A12 and the customer agent and backend assignment brief.
