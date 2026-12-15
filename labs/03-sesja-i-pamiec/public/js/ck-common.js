// Wspólny start ekranów ChatKit: sprawdzenie logowania i roli, konfiguracja <openai-chatkit>, odświeżanie powiadomień.
// ChatKit sam obsługuje listę wątków, historię po F5, streaming i renderowanie widgetów - tu tylko konfiguracja.

const POLL_MS = 5000; // fetchUpdates(): dociąga elementy dopisane przez serwer poza turą (powiadomienia o zgłoszeniach)

export async function start({ role, title, greeting, placeholder, prompts, tools }) {
  const res = await fetch("/api/me", { credentials: "include" });
  if (res.status === 401) return void (location.href = "/login.html?ui=chatkit");
  const me = await res.json();
  if (me.role !== role) return void (location.href = "/login.html?ui=chatkit"); // zła rola dla tego ekranu

  document.getElementById("who").textContent = `${me.name} (${me.role === "employee" ? "pracownik" : "klient"})`;
  document.getElementById("logout").onclick = async () => {
    await fetch("/logout", { method: "POST", credentials: "include" });
    location.href = "/login.html?ui=chatkit";
  };

  await customElements.whenDefined("openai-chatkit");
  const chat = document.getElementById("chat");
  chat.setOptions({
    api: {
      url: "/ck/chatkit",
      domainKey: "local-dev", // na localhost wystarczy dowolny niepusty ciąg (produkcja: domena z allowlisty OpenAI)
      // Auth = to samo ciasteczko sesji co w /api/*; 401 wraca na ekran logowania.
      fetch: async (url, init) => {
        const r = await fetch(url, { ...init, credentials: "include" });
        if (r.status === 401) location.href = "/login.html?ui=chatkit";
        return r;
      },
    },
    locale: "pl",
    theme: { colorScheme: "light", radius: "round", density: "normal" },
    header: { title: { text: title } },
    history: { enabled: true, showDelete: true, showRename: true },
    startScreen: { greeting, prompts },
    composer: { placeholder, ...(tools ? { tools } : {}) },
    disclaimer: { text: "Wersja ChatKit: widgety i akcje obsługuje serwer, bez udziału modelu." },
  });

  const banner = document.getElementById("error");
  chat.addEventListener("chatkit.error", (e) => {
    console.error("ChatKit:", e.detail?.error);
    banner.textContent = `Błąd ChatKit: ${e.detail?.error?.message ?? "nieznany"}`;
    banner.hidden = false;
  });
  chat.addEventListener("chatkit.response.start", () => (banner.hidden = true));

  // Powiadomienia "w trakcie czatu": odświeżaj otwarty wątek, gdy karta jest widoczna.
  setInterval(() => {
    if (!document.hidden) chat.fetchUpdates?.().catch(() => {});
  }, POLL_MS);
  window.chatkit = chat; // do podglądu w konsoli
}
