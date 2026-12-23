"use strict";

let sessionToken = null;
let customerName = "";
let chatId = createChatId();
let requestPending = false;

const loginView = document.getElementById("login-view");
const chatView = document.getElementById("chat-view");
const ticketsView = document.getElementById("tickets-view");
const loginForm = document.getElementById("login-form");
const loginButton = document.getElementById("login-button");
const loginMessage = document.getElementById("login-message");
const signedInControls = document.getElementById("signed-in-controls");
const customerGreeting = document.getElementById("customer-greeting");
const conversation = document.getElementById("conversation");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const sendButton = document.getElementById("send-button");
const typingIndicator = document.getElementById("typing-indicator");
const chatMessage = document.getElementById("chat-message");
const talkButton = document.getElementById("talk-button");
const newChatButton = document.getElementById("new-chat-button");
const ticketsButton = document.getElementById("tickets-button");
const logoutButton = document.getElementById("logout-button");
const refreshTicketsButton = document.getElementById("refresh-tickets-button");
const backToChatButton = document.getElementById("back-to-chat-button");
const ticketList = document.getElementById("ticket-list");
const ticketsMessage = document.getElementById("tickets-message");

function createChatId() {
  if (window.crypto && typeof window.crypto.randomUUID === "function") {
    return window.crypto.randomUUID();
  }
  return `chat-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function setVisible(element, visible) {
  element.hidden = !visible;
}

function showNotice(element, message) {
  element.textContent = message;
  setVisible(element, Boolean(message));
}

function showLogin(notice = "") {
  setVisible(loginView, true);
  setVisible(chatView, false);
  setVisible(ticketsView, false);
  setVisible(signedInControls, false);
  showNotice(loginMessage, notice);
  document.getElementById("customer-id").focus();
}

function showChat() {
  setVisible(loginView, false);
  setVisible(chatView, true);
  setVisible(ticketsView, false);
  setVisible(signedInControls, true);
}

function showTickets() {
  setVisible(loginView, false);
  setVisible(chatView, false);
  setVisible(ticketsView, true);
  setVisible(signedInControls, true);
}

function setPending(pending) {
  requestPending = pending;
  sendButton.disabled = pending;
  talkButton.disabled = pending;
  newChatButton.disabled = pending;
  ticketsButton.disabled = pending;
  logoutButton.disabled = pending;
  refreshTicketsButton.disabled = pending;
  backToChatButton.disabled = pending;
  setVisible(typingIndicator, pending);
}

class BackendError extends Error {
  constructor(status) {
    super("The support service could not complete that request.");
    this.status = status;
  }
}

async function requestBackend(path, options = {}, authenticated = false) {
  const headers = { "Content-Type": "application/json" };
  if (authenticated) {
    if (!sessionToken) {
      throw new BackendError(401);
    }
    headers.Authorization = `Bearer ${sessionToken}`;
  }

  let response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch {
    throw new BackendError(0);
  }

  let data = {};
  try {
    data = await response.json();
  } catch {
    if (response.ok) {
      throw new BackendError(response.status);
    }
  }
  if (!response.ok) {
    throw new BackendError(response.status);
  }
  return data;
}

function addWelcomeMessage() {
  const welcome = document.createElement("article");
  welcome.className = "message assistant-message";
  const body = document.createElement("p");
  body.className = "message-body";
  body.textContent = `Welcome${customerName ? `, ${customerName}` : ""}. Ask me about QuickBasket delivery, products, orders, or refunds.`;
  welcome.append(body);
  conversation.append(welcome);
}

function addMessage(role, text, details = {}) {
  const article = document.createElement("article");
  article.className = role === "user" ? "message user-message" : "message assistant-message";

  const body = document.createElement("p");
  body.className = "message-body";
  body.textContent = text;
  article.append(body);

  if (role !== "user") {
    const sources = Array.isArray(details.sources)
      ? details.sources.filter((source) => typeof source === "string" && source.trim())
      : [];
    const sourceBlock = document.createElement("div");
    sourceBlock.className = "message-sources";
    if (sources.length) {
      const sourceLabel = document.createElement("strong");
      sourceLabel.textContent = "Sources";
      const sourceList = document.createElement("ul");
      for (const source of sources) {
        const item = document.createElement("li");
        item.textContent = source;
        sourceList.append(item);
      }
      sourceBlock.append(sourceLabel, sourceList);
    } else {
      sourceBlock.textContent = "No help-center sources were returned for this answer.";
    }
    article.append(sourceBlock);

    const ticket = details.ticket;
    if (ticket && typeof ticket.ticket_id === "string" && typeof ticket.status === "string") {
      const ticketStatus = document.createElement("p");
      ticketStatus.className = "ticket-status";
      ticketStatus.textContent = `Ticket ${ticket.ticket_id} is ${ticket.status}. Our team replies within 24 hours.`;
      article.append(ticketStatus);
    }
  }

  conversation.append(article);
  conversation.scrollTop = conversation.scrollHeight;
}

function resetConversation() {
  conversation.replaceChildren();
  chatId = createChatId();
  addWelcomeMessage();
  showNotice(chatMessage, "");
  chatInput.value = "";
}

function clearCustomerState() {
  sessionToken = null;
  customerName = "";
  chatId = createChatId();
  customerGreeting.textContent = "";
  conversation.replaceChildren();
  ticketList.replaceChildren();
  showNotice(chatMessage, "");
  showNotice(ticketsMessage, "");
  loginForm.reset();
}

function expireSession() {
  clearCustomerState();
  showLogin("Your session has expired. Please sign in again.");
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (requestPending) return;

  showNotice(loginMessage, "");
  loginButton.disabled = true;
  try {
    const formData = new FormData(loginForm);
    const result = await requestBackend(
      "/api/login",
      {
        method: "POST",
        body: JSON.stringify({
          customer_id: String(formData.get("customer_id") || "").trim(),
          last4: String(formData.get("last4") || "").trim(),
        }),
      },
    );
    if (typeof result.token !== "string" || !result.token) {
      throw new BackendError(0);
    }
    sessionToken = result.token;
    customerName = typeof result.name === "string" ? result.name : "";
    customerGreeting.textContent = customerName ? `Signed in as ${customerName}` : "Signed in";
    resetConversation();
    showChat();
    chatInput.focus();
  } catch {
    showNotice(loginMessage, "We couldn't sign you in. Check your customer ID and last four phone digits, then try again.");
  } finally {
    loginButton.disabled = false;
  }
});

async function sendMessage(message) {
  const cleanMessage = message.trim();
  if (!cleanMessage || requestPending || !sessionToken) return;

  showNotice(chatMessage, "");
  addMessage("user", cleanMessage);
  setPending(true);
  try {
    const result = await requestBackend(
      "/api/chat",
      {
        method: "POST",
        body: JSON.stringify({ chat_id: chatId, message: cleanMessage }),
      },
      true,
    );
    const reply = typeof result.reply === "string"
      ? result.reply
      : "Sorry, I couldn't complete that request. Please try again.";
    addMessage("assistant", reply, {
      sources: result.sources,
      ticket: result.ticket,
    });
  } catch (error) {
    if (error.status === 401) {
      expireSession();
    } else {
      addMessage(
        "assistant",
        "Sorry, I couldn't reach QuickBasket Support just now. Please try again or use “Talk to a person”.",
      );
    }
  } finally {
    setPending(false);
  }
}

chatForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (requestPending) return;
  const message = chatInput.value;
  if (!message.trim()) return;
  chatInput.value = "";
  await sendMessage(message);
  if (sessionToken) chatInput.focus();
});

talkButton.addEventListener("click", async () => {
  await sendMessage("I would like to talk to a person.");
});

newChatButton.addEventListener("click", () => {
  if (requestPending) return;
  resetConversation();
  chatInput.focus();
});

function renderTickets(tickets) {
  ticketList.replaceChildren();
  if (!tickets.length) {
    const empty = document.createElement("p");
    empty.className = "empty-state";
    empty.textContent = "You don't have any support tickets yet.";
    ticketList.append(empty);
    return;
  }

  for (const ticket of tickets) {
    if (!ticket || typeof ticket.ticket_id !== "string") continue;
    const card = document.createElement("article");
    card.className = "ticket-card";

    const heading = document.createElement("div");
    heading.className = "ticket-card-heading";
    const number = document.createElement("h2");
    number.textContent = ticket.ticket_id;
    const status = document.createElement("span");
    status.className = "status-pill";
    status.textContent = typeof ticket.status === "string" ? ticket.status : "status unavailable";
    heading.append(number, status);
    card.append(heading);

    if (typeof ticket.summary === "string" && ticket.summary) {
      const summary = document.createElement("p");
      summary.className = "ticket-summary";
      summary.textContent = ticket.summary;
      card.append(summary);
    }
    const staffReply = document.createElement("p");
    staffReply.className = "staff-reply";
    staffReply.textContent = typeof ticket.staff_reply === "string" && ticket.staff_reply
      ? `Team reply: ${ticket.staff_reply}`
      : "Our team has not replied yet.";
    card.append(staffReply);
    ticketList.append(card);
  }
}

async function loadTickets() {
  if (requestPending || !sessionToken) return;
  showTickets();
  showNotice(ticketsMessage, "");
  setPending(true);
  refreshTicketsButton.textContent = "Loading...";
  try {
    const result = await requestBackend("/api/tickets", {}, true);
    renderTickets(Array.isArray(result.tickets) ? result.tickets : []);
  } catch (error) {
    if (error.status === 401) {
      expireSession();
    } else {
      showNotice(ticketsMessage, "Sorry, your tickets couldn't be loaded. Please try again.");
    }
  } finally {
    refreshTicketsButton.textContent = "Refresh";
    setPending(false);
  }
}

ticketsButton.addEventListener("click", loadTickets);
refreshTicketsButton.addEventListener("click", loadTickets);
backToChatButton.addEventListener("click", () => {
  showChat();
  chatInput.focus();
});

logoutButton.addEventListener("click", async () => {
  if (requestPending || !sessionToken) return;
  setPending(true);
  let logoutConfirmed = false;
  try {
    await requestBackend("/api/logout", { method: "POST" }, true);
    logoutConfirmed = true;
  } catch {
    logoutConfirmed = false;
  } finally {
    setPending(false);
    clearCustomerState();
    showLogin(
      logoutConfirmed
        ? "You have logged out."
        : "This browser has been signed out, but the backend could not confirm logout. Check your connection.",
    );
  }
});

showLogin();
