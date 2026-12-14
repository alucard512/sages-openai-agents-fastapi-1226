// Wspólny kod stron: zapytania do API, przekierowanie po 401 i pasek nawigacji.

async function api(path, options) {
  const response = await fetch(path, options);
  // Brak sesji (lub wygasła po restarcie serwera) - wracamy na stronę logowania.
  if (response.status === 401) {
    window.location.href = "/login.html";
    throw new Error("Zaloguj się, aby kontynuować.");
  }
  const data = response.status === 204 ? null : await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Błąd zapytania.");
  return data;
}

// Rysuje nawigację (Czat / Zamówienia / Wyloguj) i zwraca zalogowanego użytkownika.
async function initNav(active) {
  const user = await api("/api/me");
  const link = (href, label) =>
    `<a href="${href}" class="px-3 py-1 rounded ${active === href ? "bg-blue-600 text-white" : "hover:bg-slate-100"}">${label}</a>`;
  document.getElementById("nav").innerHTML = `
    <nav class="bg-white rounded-lg shadow px-4 py-2 flex items-center gap-2 text-sm">
      ${link("/chat.html", "Czat")}
      ${link("/orders.html", "Zamówienia")}
      <span class="ml-auto text-xs text-slate-500"></span>
      <button id="logout" type="button" class="border rounded px-2 py-1 text-xs">Wyloguj</button>
    </nav>`;
  document.querySelector("#nav span").textContent = `${user.name} (${user.email})`;
  document.getElementById("logout").addEventListener("click", async () => {
    await api("/logout", { method: "POST" }).catch(() => {});
    window.location.href = "/login.html";
  });
  return user;
}
