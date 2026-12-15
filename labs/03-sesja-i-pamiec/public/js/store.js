// Współdzielony stan frontu (signals) i akcje wywołujące API. Każda strona importuje ten sam moduł.
import { signal } from "@preact/signals";
import { api, patch, post, put, sse } from "./api.js";

export const me = signal(null);
export const chats = signal([]);
export const chatId = signal(null);
export const items = signal([]); // kind: message | tool_call | tool_output
export const facts = signal({});
export const streamingText = signal("");
export const busy = signal(false);
export const error = signal("");
export const claims = signal([]);

const fail = (err) => (error.value = err.message);

export async function loadMe() {
  me.value = await api("/api/me");
}

export async function loadChats() {
  chats.value = await api("/api/chats");
}

export async function loadClaims(params = {}) {
  const query = new URLSearchParams(params).toString();
  claims.value = await api(`/api/claims${query ? `?${query}` : ""}`);
}

// F5: stan czatu odtwarzany z API (SQLiteSession + fakty), id bieżącego czatu trzymamy w URL (#id).
export async function openChat(id) {
  const detail = await api(`/api/chats/${id}`);
  chatId.value = id;
  location.hash = id;
  items.value = detail.items;
  facts.value = detail.facts;
  streamingText.value = "";
}

export async function newChat() {
  const chat = await post("/api/chats");
  await loadChats();
  await openChat(chat.chat_id);
}

export async function init() {
  try {
    await Promise.all([loadMe(), loadChats()]);
    const wanted = location.hash.slice(1);
    const known = chats.value.map((c) => c.chat_id);
    const id = known.includes(wanted) ? wanted : known[0];
    if (id) await openChat(id);
  } catch (err) {
    fail(err);
  }
}

// Przełącznik per czat (tylko pracownik): narzędzia serwera MCP Confuzilla w agencie staff. Serwer startuje proces Node.
export async function toggleConfuzilla(enabled) {
  if (busy.value) return;
  error.value = "";
  try {
    if (!chatId.value) await newChat();
    await put(`/api/chats/${chatId.value}/confuzilla`, { enabled });
    facts.value = { ...facts.value, confuzilla: enabled };
  } catch (err) {
    fail(err);
  }
}

export async function savePreference(key, value) {
  try {
    me.value = await patch("/api/me/preferences", { [key]: value });
  } catch (err) {
    fail(err);
  }
}

export async function send(text) {
  if (!text.trim() || busy.value) return;
  error.value = "";
  busy.value = true;
  try {
    if (!chatId.value) await newChat();
    items.value = [...items.value, { kind: "message", role: "user", text }];
    streamingText.value = "";
    let reply = "";
    for await (const event of sse(`/api/chats/${chatId.value}/stream`, { message: text })) {
      if (event.type === "delta") streamingText.value += event.text;
      else if (event.type === "notification") {
        items.value = [...items.value, { kind: "notification", text: event.text }];
      }
      else if (event.type === "tool_called") {
        items.value = [...items.value, { kind: "tool_call", name: event.name, arguments: event.arguments }];
      } else if (event.type === "tool_output") {
        items.value = [...items.value, { kind: "tool_output", output: event.output }];
      } else if (event.type === "handoff") {
        items.value = [...items.value, { kind: "tool_call", name: `handoff: ${event.from} -> ${event.to}`, arguments: "" }];
      } else if (event.type === "done") {
        reply = event.reply;
        facts.value = event.facts;
      } else if (event.type === "error") throw new Error(event.detail);
    }
    streamingText.value = "";
    items.value = [...items.value, { kind: "message", role: "assistant", text: reply }];
    // Tytuł czatu, preferencje (update_preferences) i statusy zgłoszeń mogły się zmienić w tej turze.
    await Promise.all([loadChats(), loadMe(), loadClaims()]);
  } catch (err) {
    fail(err);
  } finally {
    busy.value = false;
  }
}

export async function logout() {
  await post("/logout");
  location.href = "/login.html";
}
