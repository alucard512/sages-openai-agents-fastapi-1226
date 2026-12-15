// Polskie etykiety dla identyfikatorów z API (w DB/API stany są angielskie - D18).
export const STATUS_LABELS = {
  received: "przyjęte",
  auto_review: "automatyczne review",
  awaiting_human_review: "oczekuje na pracownika",
  under_review: "rozpatrywane przez pracownika",
  accepted: "zaakceptowane",
  rejected: "odrzucone",
};

export const STATUS_COLORS = {
  received: "bg-slate-200 text-slate-800",
  auto_review: "bg-sky-100 text-sky-800",
  awaiting_human_review: "bg-amber-100 text-amber-800",
  under_review: "bg-violet-100 text-violet-800",
  accepted: "bg-green-100 text-green-800",
  rejected: "bg-red-100 text-red-800",
};

export const PREF_OPTIONS = {
  lang: ["pl", "en"],
  tone: ["formalny", "swobodny"],
  verbosity: ["krótko", "szczegółowo"],
  notify_channel: ["email", "sms", "brak"],
};

export const PREF_LABELS = {
  lang: "Język",
  tone: "Ton",
  verbosity: "Długość odpowiedzi",
  notify_channel: "Kanał powiadomień",
};
