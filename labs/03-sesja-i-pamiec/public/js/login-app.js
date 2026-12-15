import { html, render } from "htm/preact";
import { useEffect, useState } from "preact/hooks";
import { api, post } from "./api.js";

function Login() {
  const [users, setUsers] = useState([]);
  const [error, setError] = useState("");
  // Interfejs: własny front Preact albo ChatKit (?ui=chatkit) - ten sam backend usług, dwa różne API.
  const [ck, setCk] = useState(new URLSearchParams(location.search).get("ui") === "chatkit");

  useEffect(() => {
    api("/api/users").then(setUsers).catch((err) => setError(err.message));
  }, []);

  const login = async (user) => {
    try {
      await post("/login", { user_id: user.user_id });
      // ?next=/sciezka (np. ekran zgody MCP): tylko adresy lokalne, nigdy zewnętrzne.
      const next = new URLSearchParams(location.search).get("next");
      if (next && next.startsWith("/") && !next.startsWith("//")) {
        location.href = next;
        return;
      }
      const page = user.role === "employee" ? "staff" : "chat";
      location.href = ck ? `/ck-${page}.html` : `/${page}.html`;
    } catch (err) {
      setError(err.message);
    }
  };

  return html`
    <div class="w-full max-w-sm bg-white rounded-lg shadow p-6 space-y-3">
      <h1 class="font-semibold text-lg">Logowanie</h1>
      <p class="text-xs text-slate-500">Logowanie szkoleniowe - bez hasła, wybierz konto.</p>
      ${users.map((u) => html`
        <button key=${u.user_id} class="w-full text-left border rounded px-3 py-2 hover:bg-slate-50" onClick=${() => login(u)}>
          <b>${u.login}</b> - ${u.name}
          <span class="float-right text-xs px-2 py-0.5 rounded bg-slate-200">${u.role === "employee" ? "pracownik" : "klient"}</span>
        </button>`)}
      <label class="flex items-center gap-2 text-sm text-slate-600">
        <input type="checkbox" checked=${ck} onChange=${(e) => setCk(e.target.checked)} />
        Interfejs ChatKit (zamiast własnego frontu Preact)
      </label>
      <div class="text-sm text-red-700">${error}</div>
    </div>`;
}

render(html`<${Login} />`, document.getElementById("app"));
