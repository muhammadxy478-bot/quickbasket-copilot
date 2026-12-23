import { api } from "/static/js/api.js";

const state = {
  threadId: null,
  busy: false,
  pendingApprovals: [],
  allProducts: [],
  activeCategory: "all",
};

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function statusBadge(status) {
  const s = String(status || "").toLowerCase();
  if (s === "delivered") return `<span class="badge badge-ok">${escapeHtml(s)}</span>`;
  if (s === "cancelled") return `<span class="badge badge-danger">${escapeHtml(s)}</span>`;
  if (s === "out_for_delivery") return `<span class="badge badge-teal">out for delivery</span>`;
  return `<span class="badge badge-warn">${escapeHtml(s)}</span>`;
}

function levelBadge(level) {
  if (level === "ERROR") return `<span class="badge badge-danger">ERROR</span>`;
  if (level === "WARNING") return `<span class="badge badge-warn">WARNING</span>`;
  return `<span class="badge badge-ok">INFO</span>`;
}

function setThreadId(threadId) {
  state.threadId = threadId;
  const el = document.getElementById("thread-badge");
  if (el) {
    el.textContent = threadId ? threadId.slice(0, 8) : "—";
    el.title = threadId || "";
  }
}

function switchTab(target) {
  document
    .querySelectorAll("#nav-tabs .nav-pill, #staff-tab-btn")
    .forEach((btn) => btn.classList.toggle("active", btn.dataset.tab === target));
  document
    .querySelectorAll(".tab-panel")
    .forEach((panel) => panel.classList.toggle("active", panel.id === `tab-${target}`));

  if (target === "orders") loadOrders();
  if (target === "products") loadProducts("", true);
  if (target === "policies") loadPolicies();
  if (target === "staff") refreshStaffWorkspace();
}

function appendMessage(role, text, { status = "completed" } = {}) {
  const container = document.getElementById("chat-messages");
  const row = document.createElement("div");
  row.className = `msg-row ${role === "user" ? "user" : "assistant"}`;

  let bubbleClass = "msg ";
  if (role === "user") bubbleClass += "msg-user";
  else if (role === "error") bubbleClass += "msg-assistant msg-error";
  else if (status === "blocked") bubbleClass += "msg-assistant msg-blocked";
  else bubbleClass += "msg-assistant";

  if (role === "user") {
    row.innerHTML = `<div class="${bubbleClass}"><div class="msg-body">${escapeHtml(text)}</div></div>`;
  } else {
    row.innerHTML = `
      <div class="msg-avatar" aria-hidden="true">QB</div>
      <div class="${bubbleClass}"><div class="msg-body">${escapeHtml(text)}</div></div>
    `;
  }

  container.appendChild(row);
  container.scrollTop = container.scrollHeight;
  return row;
}

function showTypingIndicator() {
  const container = document.getElementById("chat-messages");
  const row = document.createElement("div");
  row.className = "msg-row assistant";
  row.id = "typing-indicator";
  row.innerHTML = `
    <div class="msg-avatar" aria-hidden="true">QB</div>
    <div class="msg msg-assistant">
      <div class="typing-dots" aria-label="QuickBasket is typing">
        <span></span><span></span><span></span>
      </div>
    </div>
  `;
  container.appendChild(row);
  container.scrollTop = container.scrollHeight;
}

function removeTypingIndicator() {
  const el = document.getElementById("typing-indicator");
  if (el) el.remove();
}

function renderApprovalBanner(pendingApprovals) {
  const banner = document.getElementById("approval-banner");
  const details = document.getElementById("approval-details");
  const reasonInput = document.getElementById("approval-reason");

  state.pendingApprovals = pendingApprovals || [];
  if (!state.pendingApprovals.length) {
    banner.classList.add("hidden");
    details.innerHTML = "";
    reasonInput.value = "";
    return;
  }

  details.innerHTML = state.pendingApprovals
    .map(
      (item) => `
      <div><strong>Order:</strong> <span class="mono">${escapeHtml(item.order_id || "—")}</span></div>
      <div><strong>SKU:</strong> <span class="mono">${escapeHtml(item.sku || "—")}</span></div>
      <div><strong>Reason:</strong> ${escapeHtml(item.reason || "—")}</div>
      <div><strong>Amount:</strong> Rs. ${escapeHtml(item.amount ?? "—")}</div>
      <div><strong>Eligibility:</strong> ${
        item.eligible === true
          ? `<span class="badge badge-ok">Eligible</span>`
          : item.eligible === false
          ? `<span class="badge badge-danger">${escapeHtml(item.eligibility_message || "Not eligible")}</span>`
          : "—"
      }</div>
    `
    )
    .join("");

  banner.classList.remove("hidden");
}

function setChatBusy(busy) {
  state.busy = busy;
  document.getElementById("chat-send-btn").disabled = busy;
  document.getElementById("chat-input").disabled = busy;
  document.getElementById("approve-btn").disabled = busy;
  document.getElementById("reject-btn").disabled = busy;
}

async function handleSendChat(messageText) {
  if (state.busy) return;
  const trimmed = messageText.trim();
  appendMessage("user", trimmed || "(empty message)");
  setChatBusy(true);
  showTypingIndicator();

  try {
    const res = await api.sendChat(messageText, state.threadId);
    removeTypingIndicator();
    setThreadId(res.thread_id);
    appendMessage("assistant", res.reply, { status: res.status });
    renderApprovalBanner(res.pending_approvals);
  } catch (err) {
    removeTypingIndicator();
    appendMessage("error", err.message);
  } finally {
    setChatBusy(false);
    document.getElementById("chat-input").focus();
  }
}

async function handleApprovalDecision(decision) {
  if (state.busy || !state.threadId) return;
  const reason = document.getElementById("approval-reason").value.trim();
  setChatBusy(true);
  showTypingIndicator();

  try {
    const res = await api.resolveApproval(state.threadId, decision, reason);
    removeTypingIndicator();
    renderApprovalBanner(res.pending_approvals);
    appendMessage("assistant", res.reply, { status: res.status });
  } catch (err) {
    removeTypingIndicator();
    appendMessage("error", err.message);
  } finally {
    setChatBusy(false);
  }
}

async function startNewChat() {
  try {
    const res = await api.createThread();
    setThreadId(res.thread_id);
  } catch {
    setThreadId(null);
  }
  renderApprovalBanner([]);
  const container = document.getElementById("chat-messages");
  container.innerHTML = "";
  appendMessage(
    "assistant",
    "Assalam-o-Alaikum! Started a fresh conversation. How can I help you today?"
  );
}

async function loadHealth() {
  try {
    const health = await api.getHealth();
    const modelEl = document.getElementById("status-model");
    if (modelEl) {
      if (health.model_configured) {
        modelEl.textContent = "Configured";
        modelEl.className = "badge badge-ok";
      } else {
        modelEl.textContent = "Key Needed";
        modelEl.className = "badge badge-warn";
      }
    }
    const todayEl = document.getElementById("status-today");
    if (todayEl) todayEl.textContent = health.store_today;
    const envEl = document.getElementById("status-env");
    if (envEl) envEl.textContent = health.environment;
  } catch {
    const modelEl = document.getElementById("status-model");
    if (modelEl) {
      modelEl.textContent = "Offline";
      modelEl.className = "badge badge-danger";
    }
  }
}

function renderOrderDetail(order) {
  const el = document.getElementById("order-detail");
  const itemsHtml = order.items
    .map(
      (item) => `
      <tr>
        <td class="mono">${escapeHtml(item.sku)}</td>
        <td>${escapeHtml(item.name)}</td>
        <td>${escapeHtml(item.category)}</td>
        <td>${escapeHtml(item.qty)}</td>
        <td>Rs. ${escapeHtml(item.price)}</td>
        <td><strong>Rs. ${escapeHtml(item.line_total)}</strong></td>
      </tr>
    `
    )
    .join("");

  el.innerHTML = `
    <div class="order-meta-grid">
      <div><strong>Order ID:</strong> <span class="mono">${escapeHtml(order.order_id)}</span></div>
      <div><strong>Status:</strong> ${statusBadge(order.status)}</div>
      <div><strong>Customer:</strong> ${escapeHtml(order.customer_name)}</div>
      <div><strong>Phone:</strong> <span class="mono">${escapeHtml(order.phone)}</span></div>
      <div><strong>Area:</strong> ${escapeHtml(order.area)}</div>
      <div><strong>Placed / Delivered:</strong> ${escapeHtml(order.placed_on || "—")} / ${escapeHtml(order.delivered_on || "—")}</div>
    </div>
    ${
      order.note
        ? `<p class="muted" style="margin-bottom:10px;"><strong>Delivery note:</strong> ${escapeHtml(order.note)}</p>`
        : ""
    }
    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>SKU</th><th>Item</th><th>Category</th><th>Qty</th><th>Price</th><th>Line Total</th></tr>
        </thead>
        <tbody>${itemsHtml}</tbody>
      </table>
    </div>
    <p style="margin:10px 0 0; font-size:0.9rem;">
      <strong>Delivery Fee:</strong> Rs. ${escapeHtml(order.delivery_fee)} &nbsp;|&nbsp;
      <strong>Order Total:</strong> Rs. ${escapeHtml(order.total)}
    </p>
  `;

  document.getElementById("rc-order-id").value = order.order_id;
  if (order.items.length) {
    document.getElementById("rc-sku").value = order.items[0].sku;
  }
}

async function loadOrders() {
  const data = await api.listOrders();
  document.getElementById("orders-count").textContent = data.count;
  const tbody = document.getElementById("orders-tbody");
  tbody.innerHTML = data.orders
    .map(
      (o) => `
      <tr class="clickable" data-order-id="${escapeHtml(o.order_id)}">
        <td class="mono"><strong>${escapeHtml(o.order_id)}</strong></td>
        <td>${escapeHtml(o.customer_name)}</td>
        <td class="mono">${escapeHtml(o.phone)}</td>
        <td>${escapeHtml(o.area)}</td>
        <td>${statusBadge(o.status)}</td>
        <td>${escapeHtml(o.delivered_on || "—")}</td>
        <td>Rs. ${escapeHtml(o.total)}</td>
      </tr>
    `
    )
    .join("");

  tbody.querySelectorAll("tr[data-order-id]").forEach((row) => {
    row.addEventListener("click", async () => {
      const order = await api.getOrder(row.dataset.orderId);
      renderOrderDetail(order);
    });
  });
}

function renderProducts(products, emptyMsg) {
  const grid = document.getElementById("product-grid");
  if (!products.length) {
    grid.innerHTML = `<div class="card empty-state">${escapeHtml(emptyMsg)}</div>`;
    return;
  }

  grid.innerHTML = products
    .map(
      (p) => `
      <article class="product-card">
        <div class="product-top">
          <span class="badge badge-muted">${escapeHtml(p.category)}</span>
          <span class="badge ${p.in_stock ? "badge-ok" : "badge-danger"}">
            ${p.in_stock ? "In Stock" : "Out of Stock"}
          </span>
        </div>
        <div class="product-name">${escapeHtml(p.name)}</div>
        <div class="product-top">
          <span class="mono muted">${escapeHtml(p.sku)}</span>
          <span class="product-price">Rs. ${escapeHtml(p.price)}</span>
        </div>
        <button class="product-ask-btn" type="button" data-ask-product="${escapeHtml(p.name)} (${escapeHtml(p.sku)})">
          Ask Support About Item
        </button>
      </article>
    `
    )
    .join("");

  grid.querySelectorAll("button[data-ask-product]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const itemLabel = btn.dataset.askProduct;
      switchTab("chat");
      handleSendChat(`Tell me about ${itemLabel} — is it available and what is the delivery time?`);
    });
  });
}

async function loadProducts(query = "", includeAll = true) {
  const data = await api.searchProducts(query, includeAll);
  if (!query && includeAll) {
    state.allProducts = data.products;
    const filtered =
      state.activeCategory === "all"
        ? state.allProducts
        : state.allProducts.filter((p) => p.category === state.activeCategory);
    renderProducts(filtered, "No products found in this category.");
  } else {
    renderProducts(data.products, `No products matched "${query}".`);
  }
}

async function refreshStaffWorkspace() {
  await loadHealth();
  const [ticketsData, refundsData, logsData] = await Promise.all([
    api.listTickets(),
    api.listRefunds(),
    api.getLogs(50),
  ]);

  document.getElementById("side-tickets").textContent = ticketsData.count;
  document.getElementById("side-refunds").textContent = refundsData.count;
  document.getElementById("side-tools").textContent = logsData.summary.tool_calls;
  document.getElementById("side-blocked").textContent = logsData.summary.blocked;

  document.getElementById("tickets-count").textContent = ticketsData.count;
  const tBody = document.getElementById("tickets-tbody");
  if (!ticketsData.tickets.length) {
    tBody.innerHTML = `<tr><td colspan="5" class="empty-state">No tickets created yet.</td></tr>`;
  } else {
    tBody.innerHTML = ticketsData.tickets
      .map(
        (t) => `
        <tr>
          <td class="mono"><strong>${escapeHtml(t.ticket_id)}</strong></td>
          <td>${escapeHtml(t.category)}</td>
          <td><span class="badge ${
            t.priority === "urgent" || t.priority === "high" ? "badge-danger" : "badge-muted"
          }">${escapeHtml(t.priority)}</span></td>
          <td class="mono">${escapeHtml(t.order_id || "—")}</td>
          <td>${escapeHtml(t.summary)}</td>
        </tr>
      `
      )
      .join("");
  }

  document.getElementById("refunds-count").textContent = refundsData.count;
  const rList = document.getElementById("refunds-list");
  if (!refundsData.refunds.length) {
    rList.innerHTML = `<div class="empty-state">No refunds issued in this session yet.</div>`;
  } else {
    rList.innerHTML = refundsData.refunds
      .map(
        (r) => `
        <div class="refund-item-card">
          <div>
            <strong class="mono">${escapeHtml(r.refund_id)}</strong> •
            <span class="mono">${escapeHtml(r.order_id)}</span> /
            <span class="mono">${escapeHtml(r.sku)}</span>
            <div class="muted">${escapeHtml(r.reason)}</div>
          </div>
          <span class="badge badge-ok">Rs. ${escapeHtml(r.amount)}</span>
        </div>
      `
      )
      .join("");
  }

  const metricsEl = document.getElementById("log-metrics");
  metricsEl.innerHTML = Object.entries(logsData.summary)
    .map(
      ([k, v]) => `
      <div class="metric-card">
        <div class="metric-value">${escapeHtml(v)}</div>
        <div class="metric-label">${escapeHtml(k.replaceAll("_", " "))}</div>
      </div>
    `
    )
    .join("");

  const tbody = document.getElementById("logs-tbody");
  if (!logsData.recent.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="empty-state">No events logged yet.</td></tr>`;
  } else {
    tbody.innerHTML = logsData.recent
      .map((entry) => {
        const { time, level, event, thread_id, ...rest } = entry;
        const details = Object.keys(rest).length ? JSON.stringify(rest) : "—";
        return `
          <tr>
            <td class="mono">${escapeHtml(time || "")}</td>
            <td>${levelBadge(level)}</td>
            <td class="mono">${escapeHtml(event || "")}</td>
            <td class="mono">${escapeHtml(thread_id ? String(thread_id).slice(0, 8) : "—")}</td>
            <td class="mono">${escapeHtml(details)}</td>
          </tr>
        `;
      })
      .join("");
  }
}

async function loadPolicies() {
  const data = await api.getPolicies();
  document.getElementById("policy-content").textContent =
    data.content || "No policies available.";
}

function wireEvents() {
  document
    .querySelectorAll("#nav-tabs .nav-pill, #staff-tab-btn")
    .forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

  document.getElementById("brand-home").addEventListener("click", (e) => {
    e.preventDefault();
    switchTab("chat");
  });

  document.getElementById("chat-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = document.getElementById("chat-input");
    const value = input.value;
    input.value = "";
    handleSendChat(value);
  });

  document.getElementById("quick-prompts").addEventListener("click", (e) => {
    const chip = e.target.closest("button[data-prompt]");
    if (!chip) return;
    handleSendChat(chip.dataset.prompt);
  });

  document.getElementById("new-chat-btn").addEventListener("click", startNewChat);
  document
    .getElementById("approve-btn")
    .addEventListener("click", () => handleApprovalDecision("approve"));
  document
    .getElementById("reject-btn")
    .addEventListener("click", () => handleApprovalDecision("reject"));

  document
    .getElementById("order-lookup-form")
    .addEventListener("submit", async (e) => {
      e.preventDefault();
      const orderId = document.getElementById("order-lookup-input").value.trim();
      if (!orderId) return;
      try {
        const order = await api.getOrder(orderId);
        renderOrderDetail(order);
      } catch (err) {
        document.getElementById(
          "order-detail"
        ).innerHTML = `<div class="result-box err">${escapeHtml(err.message)}</div>`;
      }
    });

  document
    .getElementById("refund-check-form")
    .addEventListener("submit", async (e) => {
      e.preventDefault();
      const box = document.getElementById("refund-check-result");
      try {
        const res = await api.checkRefund(
          document.getElementById("rc-order-id").value.trim(),
          document.getElementById("rc-sku").value.trim(),
          document.getElementById("rc-reason").value
        );
        box.className = `result-box ${res.eligible ? "ok" : "err"}`;
        box.innerHTML = res.eligible
          ? `<strong>Eligible!</strong> Refund amount: <strong>Rs. ${escapeHtml(
              res.amount
            )}</strong> — ${escapeHtml(res.message)}`
          : `<strong>Not Eligible:</strong> ${escapeHtml(res.message)} (Rs. 0)`;
        box.classList.remove("hidden");
      } catch (err) {
        box.className = "result-box err";
        box.textContent = err.message;
        box.classList.remove("hidden");
      }
    });

  document
    .getElementById("product-search-form")
    .addEventListener("submit", (e) => {
      e.preventDefault();
      const q = document.getElementById("product-search-input").value.trim();
      loadProducts(q, !q);
    });

  document
    .getElementById("product-reset-btn")
    .addEventListener("click", () => {
      document.getElementById("product-search-input").value = "";
      state.activeCategory = "all";
      document
        .querySelectorAll("#category-filters .cat-btn")
        .forEach((b) => b.classList.toggle("active", b.dataset.category === "all"));
      loadProducts("", true);
    });

  document.getElementById("category-filters").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-category]");
    if (!btn) return;
    state.activeCategory = btn.dataset.category;
    document
      .querySelectorAll("#category-filters .cat-btn")
      .forEach((b) => b.classList.toggle("active", b === btn));
    document.getElementById("product-search-input").value = "";
    loadProducts("", true);
  });

  document.getElementById("ticket-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const box = document.getElementById("ticket-result");
    try {
      const res = await api.createTicket({
        summary: document.getElementById("tk-summary").value.trim(),
        category: document.getElementById("tk-category").value,
        priority: document.getElementById("tk-priority").value,
        order_id: document.getElementById("tk-order-id").value.trim() || null,
      });
      box.className = "result-box ok";
      box.textContent = `Ticket created: ${res.ticket_id}`;
      box.classList.remove("hidden");
      document.getElementById("ticket-form").reset();
      refreshStaffWorkspace();
    } catch (err) {
      box.className = "result-box err";
      box.textContent = err.message;
      box.classList.remove("hidden");
    }
  });

  document
    .getElementById("refresh-staff-btn")
    .addEventListener("click", refreshStaffWorkspace);
}

async function init() {
  wireEvents();
  try {
    const t = await api.createThread();
    setThreadId(t.thread_id);
  } catch {
    setThreadId(null);
  }
}

init();
