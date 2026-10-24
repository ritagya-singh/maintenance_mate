async function req(path, options) {
  let res;
  try {
    res = await fetch(`/api${path}`, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
  } catch {
    throw new Error("Can't reach the server. Check that the backend is running, then try again.");
  }
  if (!res.ok) {
    let msg = "Something went wrong. Please try again.";
    try { const d = await res.json(); if (typeof d.detail === "string") msg = d.detail; } catch {}
    throw new Error(msg);
  }
  return res.json();
}
const post = (p, body) => req(p, { method: "POST", body: JSON.stringify(body) });

export const api = {
  health: () => req("/health"),
  home: () => req("/home"),
  machines: () => req("/machines"),
  machine: (id) => req(`/machines/${id}`),
  reportProblem: (id, text) => post(`/machines/${id}/report`, { text }),
  guides: () => req("/guides"),
  guide: (id) => req(`/guides/${id}`),
  page: (id, n) => req(`/docs/${id}/pages/${n}`),
  reportGuide: (id, page, note) => post(`/guides/${id}/report`, { page, note }),
  ask: (question, machine_id, conversation_id) => post("/ask", { question, machine_id, conversation_id }),
  conversations: () => req("/conversations"),
  conversation: (id) => req(`/conversations/${id}`),
  feedback: (message_id, helpful) => post("/feedback", { message_id, helpful }),
  history: () => req("/history"),
};
