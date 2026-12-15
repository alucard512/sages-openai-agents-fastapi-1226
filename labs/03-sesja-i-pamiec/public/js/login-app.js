import { html, render } from "htm/preact";
import { useEffect, useState } from "preact/hooks";
import { api, post } from "./api.js";

function Login() {
  const [users, setUsers] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/api/users").then(setUsers).catch((err) => setError(err.message));
  }, []);

  const login = async (user) => {
    try {
      await post("/login", { user_id: user.user_id });
      location.href = user.role === "employee" ? "/staff.html" : "/chat.html";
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
      <div class="text-sm text-red-700">${error}</div>
    </div>`;
}

render(html`<${Login} />`, document.getElementById("app"));
