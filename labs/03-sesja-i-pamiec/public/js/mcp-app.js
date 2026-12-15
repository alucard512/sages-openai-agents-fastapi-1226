import { html, render } from "htm/preact";
import { useEffect, useState } from "preact/hooks";
import { api, post } from "./api.js";

// Strona tokenów MCP: po zalogowaniu (cookie) tworzysz token osobisty i kopiujesz gotowe polecenie `claude mcp add`.

function Command({ title, text }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return html`
    <div class="space-y-1">
      <div class="flex items-center justify-between text-sm">
        <b>${title}</b>
        <button class="text-xs border rounded px-2 py-0.5 hover:bg-slate-50" onClick=${copy}>${copied ? "Skopiowano" : "Kopiuj"}</button>
      </div>
      <pre class="bg-slate-900 text-slate-100 text-xs rounded p-2 overflow-x-auto whitespace-pre-wrap break-all">${text}</pre>
    </div>`;
}

function App() {
  const [info, setInfo] = useState(null);
  const [tokens, setTokens] = useState([]);
  const [name, setName] = useState("");
  const [created, setCreated] = useState(null);
  const [error, setError] = useState("");

  const load = () => api("/api/mcp/tokens").then(setTokens).catch((err) => setError(err.message));
  useEffect(() => {
    api("/api/mcp/info").then(setInfo).catch((err) => setError(err.message));
    load();
  }, []);

  const create = async () => {
    try {
      setError("");
      setCreated(await post("/api/mcp/tokens", { name }));
      setName("");
      load();
    } catch (err) {
      setError(err.message);
    }
  };

  const revoke = async (id) => {
    try {
      await api(`/api/mcp/tokens/${id}`, { method: "DELETE" });
      load();
    } catch (err) {
      setError(err.message);
    }
  };

  const role = info?.role === "employee" ? "pracownik" : "klient";
  return html`
    <div class="max-w-2xl mx-auto space-y-4">
      <div class="bg-white rounded-lg shadow p-4 space-y-1">
        <h1 class="font-semibold text-lg">Serwer MCP sklepu</h1>
        <p class="text-sm text-slate-600">
          ${info ? html`Zalogowano jako <b>${info.user}</b> (${role}).` : "Ładowanie..."}
          Narzędzia w Claude Code zależą od roli. Adres serwera: <code>${info?.url}</code>
        </p>
        <p class="text-xs text-slate-500">
          <a class="underline" href=${info?.role === "employee" ? "/staff.html" : "/chat.html"}>Wróć do aplikacji</a>
        </p>
      </div>

      <div class="bg-white rounded-lg shadow p-4 space-y-3">
        <h2 class="font-semibold">Logowanie przez OAuth (bez tokenu)</h2>
        <p class="text-sm text-slate-600">
          Dodaj serwer, a potem w Claude Code uruchom <code>/mcp</code> i wybierz „Authenticate”. Przeglądarka pokaże ekran zgody
          na podstawie tej sesji.
        </p>
        ${info && html`<${Command} title="Dodanie serwera" text=${info.commands.oauth} />`}
      </div>

      <div class="bg-white rounded-lg shadow p-4 space-y-3">
        <h2 class="font-semibold">Token osobisty (ważny 24 godziny)</h2>
        <div class="flex gap-2">
          <input class="border rounded px-2 py-1 flex-1 text-sm" placeholder="Nazwa tokenu (np. laptop)" value=${name}
            onInput=${(e) => setName(e.target.value)} maxlength="60" />
          <button class="bg-slate-800 text-white text-sm rounded px-3 py-1" onClick=${create}>Utwórz token</button>
        </div>
        ${created && html`
          <div class="border border-amber-300 bg-amber-50 rounded p-3 space-y-3">
            <p class="text-sm"><b>Skopiuj teraz</b> - pełny token nie będzie ponownie widoczny.</p>
            <${Command} title="Token" text=${created.token} />
            <${Command} title="HTTP (Claude Code)" text=${created.commands.http} />
            <${Command} title="stdio (Claude Code)" text=${created.commands.stdio} />
          </div>`}
        <div class="text-sm text-red-700">${error}</div>
      </div>

      <div class="bg-white rounded-lg shadow p-4 space-y-2">
        <h2 class="font-semibold">Twoje tokeny</h2>
        ${tokens.length === 0 && html`<p class="text-sm text-slate-500">Brak tokenów.</p>`}
        ${tokens.map((t) => html`
          <div key=${t.id} class="flex items-center justify-between border rounded px-3 py-2 text-sm">
            <div>
              <code>${t.prefix}…</code> <span class="text-xs px-2 py-0.5 rounded bg-slate-200">${t.kind}</span>
              <b class="ml-1">${t.name || t.client_id || ""}</b>
              <div class="text-xs text-slate-500">
                ${t.status} · wygasa ${new Date(t.expires_at).toLocaleString("pl-PL")}
                ${t.last_used_at ? ` · użyty ${new Date(t.last_used_at).toLocaleString("pl-PL")}` : ""}
              </div>
            </div>
            ${t.status === "aktywny" && html`<button class="text-xs border rounded px-2 py-1 hover:bg-red-50" onClick=${() => revoke(t.id)}>Unieważnij</button>`}
          </div>`)}
      </div>
    </div>`;
}

render(html`<${App} />`, document.getElementById("app"));
