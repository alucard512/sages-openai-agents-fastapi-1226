import { html, render } from "htm/preact";
import { useEffect, useState } from "preact/hooks";
import { api, post } from "./api.js";
import { ChatPane, ConfuzillaToggle, Header, StatusBadge } from "./components.js";
import { STATUS_LABELS } from "./labels.js";
import { init, me, newChat } from "./store.js";

const PAGE = 8;

// Kolejka zgłoszeń + szczegóły z akcjami przejmij / akceptuj / odrzuć (API: /api/claims).
function Queue() {
  const [status, setStatus] = useState("awaiting_human_review");
  const [offset, setOffset] = useState(0);
  const [rows, setRows] = useState([]);
  const [selected, setSelected] = useState(null);
  const [detail, setDetail] = useState(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");

  const reload = async () => {
    const params = new URLSearchParams({ limit: PAGE, offset });
    if (status) params.set("status", status);
    setRows(await api(`/api/claims?${params}`));
    if (selected) setDetail(await api(`/api/claims/${selected}`));
  };

  useEffect(() => {
    reload().catch((err) => setError(err.message));
    const timer = setInterval(() => reload().catch(() => {}), 5000); // auto-review działa w tle
    return () => clearInterval(timer);
  }, [status, offset, selected]);

  const act = async (path, body) => {
    setError("");
    try {
      await post(`/api/claims/${selected}/${path}`, body);
      setReason("");
      await reload();
    } catch (err) {
      setError(err.message);
    }
  };

  const mine = detail && detail.assignee_id === me.value?.user_id;
  return html`
    <section class="w-1/2 min-w-0 p-3 overflow-y-auto space-y-3">
      <div class="flex items-center gap-2">
        <h2 class="font-semibold">Kolejka zgłoszeń</h2>
        <select class="border rounded px-1 py-0.5 text-sm ml-auto" value=${status}
          onChange=${(e) => { setOffset(0); setStatus(e.target.value); }}>
          <option value="">wszystkie</option>
          ${Object.entries(STATUS_LABELS).map(([k, v]) => html`<option value=${k} selected=${k === status}>${v}</option>`)}
        </select>
      </div>
      <table class="w-full text-sm bg-white border rounded">
        <thead><tr class="text-left bg-slate-50"><th class="p-2">ID</th><th>Klient</th><th>Rodzaj</th><th>Zam.</th><th>Status</th></tr></thead>
        <tbody>
          ${rows.map((c) => html`
            <tr key=${c.claim_id} class=${`cursor-pointer border-t hover:bg-slate-50 ${c.claim_id === selected ? "bg-blue-50" : ""}`}
              onClick=${() => setSelected(c.claim_id)}>
              <td class="p-2 font-medium">${c.claim_id}</td><td>${c.user_id}</td><td>${c.kind}</td><td>${c.order_id}</td>
              <td><${StatusBadge} status=${c.status} /></td>
            </tr>`)}
          ${rows.length === 0 && html`<tr><td class="p-3 text-slate-500" colspan="5">Brak zgłoszeń.</td></tr>`}
        </tbody>
      </table>
      <div class="flex gap-2 text-sm">
        <button class="border rounded px-2 py-0.5 disabled:opacity-40" disabled=${offset === 0}
          onClick=${() => setOffset(Math.max(0, offset - PAGE))}>Poprzednie</button>
        <button class="border rounded px-2 py-0.5 disabled:opacity-40" disabled=${rows.length < PAGE}
          onClick=${() => setOffset(offset + PAGE)}>Następne</button>
      </div>
      ${error && html`<div class="text-sm text-red-700">${error}</div>`}
      ${detail && html`
        <div class="bg-white border rounded p-3 space-y-2 text-sm">
          <div><b>${detail.claim_id}</b> (${detail.kind}, zamówienie ${detail.order_id}, klient ${detail.user_id})
            <${StatusBadge} status=${detail.status} /></div>
          <div>Powód klienta: ${detail.reason}</div>
          ${detail.recommendation && html`
            <div class="bg-amber-50 border border-amber-200 rounded p-2">
              Rekomendacja automatu: <b>${detail.recommendation.recommendation}</b> - ${detail.recommendation.reasoning}
              ${(detail.recommendation.flags || []).map((f) => html`<div class="text-xs">⚑ ${f}</div>`)}
            </div>`}
          ${detail.status === "awaiting_human_review" && html`
            <button class="bg-violet-600 text-white rounded px-3 py-1" onClick=${() => act("take")}>Przejmij</button>`}
          ${detail.status === "under_review" && (mine ? html`
            <div class="space-y-2">
              <textarea class="w-full border rounded p-2" rows="2" placeholder="Uzasadnienie (wymagane przy odrzuceniu)"
                value=${reason} onInput=${(e) => setReason(e.target.value)}></textarea>
              <button class="bg-green-600 text-white rounded px-3 py-1 mr-2"
                onClick=${() => act("decision", { decision: "accept", reason })}>Akceptuj</button>
              <button class="bg-red-600 text-white rounded px-3 py-1"
                onClick=${() => act("decision", { decision: "reject", reason })}>Odrzuć</button>
            </div>` : html`<div class="text-slate-600">Rozpatruje pracownik ${detail.assignee_id}.</div>`)}
          ${detail.refunded > 0 && html`<div class="text-green-700">Zwrócono ${detail.refunded.toFixed(2)} PLN</div>`}
          <details>
            <summary class="cursor-pointer text-slate-600">Historia zdarzeń (${detail.events.length})</summary>
            ${detail.events.map((e) => html`
              <div class="text-xs border-t py-1">${e.created_at.slice(0, 19).replace("T", " ")} ·
                ${e.from_status || "-"} → <b>${e.to_status}</b> · ${e.actor} · ${e.note}</div>`)}
          </details>
        </div>`}
    </section>`;
}

function App() {
  useEffect(() => {
    init();
  }, []);
  return html`
    <div class="h-full flex flex-col">
      <${Header} title="Panel pracownika" />
      <div class="flex-1 flex min-h-0">
        <${Queue} />
        <div class="w-1/2 flex flex-col min-h-0 border-l bg-slate-100">
          <div class="px-3 py-2 text-sm font-semibold bg-white border-b flex items-center">
            Asystent pracownika (agent staff)
            <${ConfuzillaToggle} />
            <button class="ml-3 text-xs border rounded px-2 py-0.5 font-normal" onClick=${newChat}>Nowy czat</button>
          </div>
          <${ChatPane} />
        </div>
      </div>
    </div>`;
}

render(html`<${App} />`, document.getElementById("app"));
