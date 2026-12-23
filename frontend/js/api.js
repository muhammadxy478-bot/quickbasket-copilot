async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }

  if (!response.ok) {
    const message =
      (data && (data.detail || data.error)) ||
      `Request failed with status ${response.status}`;
    const err = new Error(message);
    err.status = response.status;
    throw err;
  }

  return data;
}

export const api = {
  getHealth: () => request("/api/health"),
  createThread: () => request("/api/chat/new", { method: "POST" }),
  sendChat: (message, threadId) =>
    request("/api/chat", {
      method: "POST",
      body: JSON.stringify({ message, thread_id: threadId }),
    }),
  resolveApproval: (threadId, decision, reason) =>
    request("/api/chat/approve", {
      method: "POST",
      body: JSON.stringify({ thread_id: threadId, decision, reason }),
    }),
  listOrders: () => request("/api/orders"),
  getOrder: (orderId) => request(`/api/orders/${encodeURIComponent(orderId)}`),
  searchProducts: (query, includeAll = false) => {
    const params = new URLSearchParams();
    if (query) params.set("q", query);
    if (includeAll) params.set("all", "true");
    return request(`/api/products?${params.toString()}`);
  },
  checkRefund: (orderId, sku, reason) =>
    request("/api/refunds/check", {
      method: "POST",
      body: JSON.stringify({ order_id: orderId, sku, reason }),
    }),
  listRefunds: () => request("/api/refunds"),
  listTickets: () => request("/api/tickets"),
  createTicket: (payload) =>
    request("/api/tickets", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getLogs: (limit = 40) => request(`/api/logs?limit=${limit}`),
  getPolicies: () => request("/api/policies"),
};
