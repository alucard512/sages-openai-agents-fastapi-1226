// Współdzielone komponenty (Preact + htm, bez bundlera). Używane przez chat.html i staff.html.
import { html } from "htm/preact";
import { useEffect, useRef, useState } from "preact/hooks";
import {
  busy, chatId, chats, claims, error, facts, items, loadClaims, logout, me, newChat, openChat,
  savePreference, send, streamingText, toggleConfuzilla,
} from "./store.js";
import { PREF_LABELS, PREF_OPTIONS, STATUS_COLORS, STATUS_LABELS } from "./labels.js";

export function Header({ title }) {
  const user = me.value;
  if (!user) return null;
  const employee = user.role === "employee";
  return html`
    <header class="bg-white border-b px-4 py-2 flex items-center gap-4">
      <h1 class="font-semibold">${title}</h1>
      <span class="text-sm text-slate-600">${user.name}
        <span class="ml-1 text-xs px-2 py-0.5 rounded bg-slate-200">${employee ? "pracownik" : "klient"}</span></span>
      <nav class="ml-auto flex gap-3 text-sm">
        <a class="text-blue-700 underline" href="/chat.html">Czat</a>
        ${employee && html`<a class="text-blue-700 underline" href="/staff.html">Panel pracownika</a>`}
        <a class="text-blue-700 underline" href="/docs" target="_blank">Swagger</a>
        <button class="text-red-700 underline" onClick=${logout}>Wyloguj</button>
      </nav>
    </header>`;
}

export function StatusBadge({ status }) {
  return html`<span class=${`text-xs px-2 py-0.5 rounded ${STATUS_COLORS[status] || "bg-slate-200"}`}>
    ${STATUS_LABELS[status] || status}</span>`;
}

// Wywołania narzędzi i handoffy są zwijane (D17) - widać je, ale nie zaśmiecają rozmowy.
function ToolItem({ item }) {
  const isCall = item.kind === "tool_call";
  return html`
    <details class="text-xs text-slate-600 bg-slate-50 border rounded px-2 py-1 max-w-[80%]">
      <summary class="cursor-pointer">${isCall ? `narzędzie: ${item.name}` : "wynik narzędzia"}</summary>
      <pre class="whitespace-pre-wrap break-all mt-1">${isCall ? item.arguments : item.output}</pre>
    </details>`;
}

// Powiadomienie o zmianie statusu zgłoszenia - wysyła je serwer, niezależnie od odpowiedzi modelu.
function Notification({ item }) {
  return html`
    <div class="flex justify-center">
      <div class="rounded border border-amber-300 bg-amber-50 text-amber-900 text-sm px-3 py-2 max-w-[80%]">
        🔔 ${item.text}</div>
    </div>`;
}

function Message({ item }) {
  const mine = item.role === "user";
  return html`
    <div class=${`flex ${mine ? "justify-end" : "justify-start"}`}>
      <div class=${`rounded-lg px-3 py-2 max-w-[80%] whitespace-pre-wrap ${mine ? "bg-blue-600 text-white" : "bg-white border"}`}>
        ${item.text}</div>
    </div>`;
}

export function ChatList() {
  return html`
    <aside class="w-56 shrink-0 bg-white border-r flex flex-col min-h-0">
      <button class="m-2 bg-blue-600 text-white rounded px-3 py-2 text-sm" onClick=${newChat}>Nowy czat</button>
      <ul class="overflow-y-auto flex-1">
        ${chats.value.map((chat) => html`
          <li key=${chat.chat_id}>
            <button
              class=${`w-full text-left px-3 py-2 text-sm border-b hover:bg-slate-50 ${chat.chat_id === chatId.value ? "bg-blue-50 font-medium" : ""}`}
              onClick=${() => openChat(chat.chat_id)}>
              <div class="truncate">${chat.title || "(nowy czat)"}</div>
              <div class="text-xs text-slate-500">${chat.updated_at.slice(0, 16).replace("T", " ")}</div>
            </button>
          </li>`)}
        ${chats.value.length === 0 && html`<li class="p-3 text-sm text-slate-500">Brak czatów - napisz wiadomość.</li>`}
      </ul>
    </aside>`;
}

// Przełącznik Confuzilli (serwer MCP: zadania CONF-* i dokumentacja DOC-*) dla bieżącego czatu pracownika.
export function ConfuzillaToggle() {
  if (me.value?.role !== "employee") return null;
  const on = !!facts.value.confuzilla;
  return html`
    <label class="ml-auto flex items-center gap-1 text-xs font-normal cursor-pointer"
      title="Narzędzia serwera MCP Confuzilla (zadania i dokumentacja) w tym czacie">
      <input type="checkbox" checked=${on} disabled=${busy.value}
        onChange=${(e) => toggleConfuzilla(e.target.checked)} />
      Confuzilla ${on ? "(połączona)" : ""}
    </label>`;
}

export function ChatPane() {
  const [text, setText] = useState("");
  const end = useRef(null);
  useEffect(() => end.current?.scrollIntoView({ block: "end" }), [items.value, streamingText.value]);

  const submit = (event) => {
    event.preventDefault();
    const value = text;
    setText("");
    send(value);
  };

  return html`
    <section class="flex-1 flex flex-col min-h-0 min-w-0">
      <div class="flex-1 overflow-y-auto p-4 space-y-2">
        ${items.value.map((item, index) =>
          item.kind === "message" ? html`<${Message} key=${index} item=${item} />`
          : item.kind === "notification" ? html`<${Notification} key=${index} item=${item} />`
          : html`<${ToolItem} key=${index} item=${item} />`)}
        ${streamingText.value && html`<${Message} item=${{ role: "assistant", text: streamingText.value }} />`}
        ${busy.value && !streamingText.value && html`<div class="text-sm text-slate-500">Asystent pracuje…</div>`}
        <div ref=${end}></div>
      </div>
      ${error.value && html`<div class="px-4 py-2 text-sm text-red-700 bg-red-50">${error.value}</div>`}
      <form class="p-3 bg-white border-t flex gap-2" onSubmit=${submit}>
        <input class="flex-1 border rounded px-3 py-2" placeholder="Napisz wiadomość…" value=${text}
          onInput=${(e) => setText(e.target.value)} disabled=${busy.value} />
        <button class="bg-blue-600 text-white px-4 py-2 rounded disabled:opacity-50" disabled=${busy.value}>Wyślij</button>
      </form>
    </section>`;
}

function Preferences() {
  const user = me.value;
  return html`
    <div>
      <h2 class="font-semibold text-sm mb-1">Preferencje</h2>
      ${Object.entries(PREF_OPTIONS).map(([key, options]) => html`
        <label class="flex items-center justify-between text-sm mb-1" key=${key}>
          ${PREF_LABELS[key]}
          <select class="border rounded px-1 py-0.5" value=${user[key]}
            onChange=${(e) => savePreference(key, e.target.value)}>
            ${options.map((o) => html`<option value=${o} selected=${o === user[key]}>${o}</option>`)}
          </select>
        </label>`)}
      <p class="text-xs text-slate-500">Zmienisz je też rozmową, np. "mów po angielsku".</p>
    </div>`;
}

function Facts() {
  const f = facts.value;
  const rows = [
    ["zamówienie", f.active_order_id],
    ["zgłoszenie", f.active_claim_id],
    ["problem", f.issue],
    ...(f.notes || []).map((n) => ["notatka", n]),
  ].filter(([, value]) => value !== null && value !== undefined && value !== "");
  return html`
    <div>
      <h2 class="font-semibold text-sm mb-1">Fakty z rozmowy</h2>
      ${rows.length === 0 ? html`<p class="text-xs text-slate-500">Jeszcze nic nie zapamiętano.</p>` : rows.map(([k, v]) =>
        html`<div class="text-sm"><span class="text-slate-500">${k}:</span> ${v}</div>`)}
    </div>`;
}

function MyClaims() {
  useEffect(() => {
    loadClaims().catch(() => {});
    const timer = setInterval(() => loadClaims().catch(() => {}), 5000); // statusy zmieniają się w tle
    return () => clearInterval(timer);
  }, []);
  return html`
    <div>
      <h2 class="font-semibold text-sm mb-1">Moje zgłoszenia</h2>
      ${claims.value.length === 0 && html`<p class="text-xs text-slate-500">Brak zgłoszeń.</p>`}
      ${claims.value.map((c) => html`
        <div class="text-sm border-b py-1" key=${c.claim_id}>
          <b>${c.claim_id}</b> ${c.kind}, zam. ${c.order_id} <${StatusBadge} status=${c.status} />
          ${c.refunded > 0 && html`<div class="text-xs text-green-700">zwrócono ${c.refunded.toFixed(2)} PLN</div>`}
        </div>`)}
    </div>`;
}

export function SidePanel() {
  if (!me.value) return null;
  return html`
    <aside class="w-64 shrink-0 bg-white border-l p-3 space-y-4 overflow-y-auto">
      <${Preferences} />
      <${Facts} />
      <${ConfuzillaToggle} />
      ${me.value.role === "customer" && html`<${MyClaims} />`}
    </aside>`;
}
