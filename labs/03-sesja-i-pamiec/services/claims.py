#!/usr/bin/env python3

import json
from datetime import date

from db import Database, now
from rbac import Actor
from services.fixtures import (
    AUTO_ACCEPT_MAX_TOTAL, COMPLAINT_WINDOW_DAYS, RETURN_WINDOW_DAYS, TODAY,
)
from services.orders import OrderService

# Maszyna stanów reklamacji: jedyne dozwolone przejścia (sekcja 11 planu).
RECEIVED = "received"
AUTO_REVIEW = "auto_review"
AWAITING = "awaiting_human_review"
UNDER_REVIEW = "under_review"
ACCEPTED = "accepted"
REJECTED = "rejected"

TRANSITIONS: dict[str, set[str]] = {
    RECEIVED: {AUTO_REVIEW},
    AUTO_REVIEW: {ACCEPTED, AWAITING},
    AWAITING: {UNDER_REVIEW},
    UNDER_REVIEW: {ACCEPTED, REJECTED},
}

# Polskie etykiety dla UI i komunikatów (w DB/API zostają identyfikatory angielskie).
STATUS_LABELS = {
    RECEIVED: "przyjęte",
    AUTO_REVIEW: "automatyczne review",
    AWAITING: "oczekuje na pracownika",
    UNDER_REVIEW: "rozpatrywane przez pracownika",
    ACCEPTED: "zaakceptowane",
    REJECTED: "odrzucone",
}


class ClaimError(Exception):
    """Błąd domenowy. code: not_found | invalid | conflict (REST mapuje na 404 / 422 / 409)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class ClaimService:
    """Reklamacje i zwroty zapisane w SQLite, z jednym punktem zmiany stanu: transition()."""

    def __init__(self, db: Database, orders: OrderService, today: date = TODAY) -> None:
        self.db = db
        self._orders = orders
        self._today = today

    # --- odczyt ---
    @staticmethod
    def _to_dict(row) -> dict:
        claim = dict(row)
        raw = claim.pop("recommendation_json")
        claim["recommendation"] = json.loads(raw) if raw else None
        claim["status_label"] = STATUS_LABELS.get(claim["status"], claim["status"])
        return claim

    def _load(self, conn, claim_id: str, actor: Actor | None = None):
        row = conn.execute("SELECT * FROM claims WHERE claim_id = ?", (claim_id,)).fetchone()
        # Cudze zgłoszenie klienta wygląda jak nieistniejące.
        if row is None or (actor is not None and not self._can_see(row, actor)):
            raise ClaimError("not_found", f"Nie znaleziono zgłoszenia {claim_id}")
        return row

    @staticmethod
    def _can_see(row, actor: Actor) -> bool:
        return actor.can("claims:read_all") or (
            actor.can("claims:read_own") and row["user_id"] == actor.user_id
        )

    def get_internal(self, claim_id: str) -> dict:
        """Odczyt dla procesów systemowych (auto-review) - bez kontroli RBAC."""
        with self.db.connect() as conn:
            return self._to_dict(self._load(conn, claim_id))

    def get_claim(self, claim_id: str, actor: Actor) -> dict:
        with self.db.connect() as conn:
            claim = self._to_dict(self._load(conn, claim_id, actor))
            events = conn.execute(
                "SELECT from_status, to_status, actor, note, created_at FROM claim_events"
                " WHERE claim_id = ? ORDER BY id", (claim_id,)
            ).fetchall()
        claim["events"] = [dict(e) for e in events]
        return claim

    def list_claims(
        self, actor: Actor, status: str | None = None, user_id: int | None = None,
        limit: int = 50, offset: int = 0,
    ) -> list[dict]:
        """Klient: własne zgłoszenia. Pracownik (claims:read_all): wszystkie, z filtrami."""
        if actor.can("claims:read_all"):
            target = user_id
        else:
            actor.require("claims:read_own")
            if user_id is not None and user_id != actor.user_id:
                actor.require("claims:read_all")
            target = actor.user_id
        sql, params = "SELECT * FROM claims WHERE 1=1", []
        if target is not None:
            sql += " AND user_id = ?"
            params.append(target)
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY created_at, claim_id LIMIT ? OFFSET ?"
        params += [max(1, min(limit, 100)), max(0, offset)]
        with self.db.connect() as conn:
            return [self._to_dict(r) for r in conn.execute(sql, params).fetchall()]

    # --- tworzenie ---
    def create_claim(
        self, actor: Actor, order_id: int, kind: str, reason: str, chat_id: str | None = None
    ) -> dict:
        actor.require("claims:create_own")
        if kind not in ("zwrot", "reklamacja"):
            raise ClaimError("invalid", "Rodzaj zgłoszenia musi być 'zwrot' lub 'reklamacja'")
        order = self._orders.get_order(order_id, actor)
        if "error" in order:
            raise ClaimError("not_found", order["error"])
        if order["status"] != "dostarczone" or not order["delivered_at"]:
            raise ClaimError("invalid", f"Zamówienie {order_id} nie zostało dostarczone - nie można złożyć zgłoszenia")
        days = (self._today - date.fromisoformat(order["delivered_at"])).days
        limit = RETURN_WINDOW_DAYS if kind == "zwrot" else COMPLAINT_WINDOW_DAYS
        if days > limit:
            raise ClaimError("invalid", f"Minął termin na {kind} ({days} dni od dostarczenia, limit {limit} dni)")
        ts = now()
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute(
                "SELECT 1 FROM claims WHERE user_id = ? AND order_id = ? AND kind = ?",
                (actor.user_id, order_id, kind),
            ).fetchone():
                raise ClaimError("conflict", f"Zgłoszenie ({kind}) dla zamówienia {order_id} już istnieje")
            last = conn.execute(
                "SELECT MAX(CAST(SUBSTR(claim_id, 3) AS INTEGER)) FROM claims"
            ).fetchone()[0] or 0
            claim_id = f"R-{last + 1}"
            conn.execute(
                "INSERT INTO claims (claim_id, user_id, order_id, kind, reason, status, source_chat_id,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (claim_id, actor.user_id, order_id, kind, reason, RECEIVED, chat_id, ts, ts),
            )
            self._event(conn, claim_id, None, RECEIVED, f"user:{actor.user_id}", "zgłoszenie przyjęte")
            return self._to_dict(conn.execute("SELECT * FROM claims WHERE claim_id = ?", (claim_id,)).fetchone())

    # --- silnik przejść ---
    @staticmethod
    def _event(conn, claim_id, from_status, to_status, who, note="") -> None:
        conn.execute(
            "INSERT INTO claim_events (claim_id, from_status, to_status, actor, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (claim_id, from_status, to_status, who, note, now()),
        )

    def transition(self, claim_id: str, to: str, who: str, note: str = "", **fields) -> dict:
        """Jedyny punkt zmiany stanu: sprawdza tabelę przejść, zapisuje stan, zdarzenie i (dla accepted/rejected)
        powiadomienie w jednej transakcji. `fields` to dodatkowe kolumny (assignee_id, decision_reason, ...)."""
        allowed_columns = {"assignee_id", "decision_reason", "recommendation_json", "refunded"}
        if not set(fields) <= allowed_columns:
            raise ValueError(f"Niedozwolone pola: {set(fields) - allowed_columns}")
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._load(conn, claim_id)
            if to not in TRANSITIONS.get(row["status"], set()):
                raise ClaimError("conflict", f"Niedozwolone przejście {row['status']} -> {to} dla {claim_id}")
            sets = ", ".join([f"{k} = ?" for k in fields] + ["status = ?", "updated_at = ?"])
            conn.execute(
                f"UPDATE claims SET {sets} WHERE claim_id = ?",
                [*fields.values(), to, now(), claim_id],
            )
            self._event(conn, claim_id, row["status"], to, who, note)
            if to in (ACCEPTED, REJECTED):
                self._notify(conn, row, to, fields)
            return self._to_dict(conn.execute("SELECT * FROM claims WHERE claim_id = ?", (claim_id,)).fetchone())

    @staticmethod
    def _notify(conn, row, to: str, fields: dict) -> None:
        text = f"Zgłoszenie {row['claim_id']} ({row['kind']}, zamówienie {row['order_id']}) zostało "
        if to == ACCEPTED:
            text += "zaakceptowane"
            if fields.get("refunded"):
                text += f"; zwrócono {fields['refunded']:.2f} PLN"
        else:
            text += f"odrzucone. Powód: {fields.get('decision_reason') or 'brak'}"
        conn.execute(
            "INSERT INTO notifications (user_id, claim_id, text, created_at) VALUES (?, ?, ?, ?)",
            (row["user_id"], row["claim_id"], text, now()),
        )

    def _accept(self, claim_id: str, who: str, note: str, **fields) -> dict:
        """accepted + auto-refund dla zwrotu (kwota z zamówienia) - w jednej transakcji."""
        with self.db.connect() as conn:
            row = self._load(conn, claim_id)
        if row["kind"] == "zwrot":
            order = self._orders.get_order(row["order_id"], Actor(row["user_id"], "customer"))
            fields["refunded"] = order["total"]
            note = f"{note}; auto-refund {order['total']:.2f} PLN".lstrip("; ")
        return self.transition(claim_id, ACCEPTED, who, note, **fields)

    # --- kroki grafu: auto-review ---
    def start_auto_review(self, claim_id: str) -> dict:
        return self.transition(claim_id, AUTO_REVIEW, "system:auto_review", "start automatycznego review")

    def check_auto_accept(self, claim: dict) -> tuple[bool, str]:
        """Reguły łatwego przypadku: zwrot + okno 14 dni + kwota <= limit (duplikat odrzuca create_claim)."""
        if claim["kind"] != "zwrot":
            return False, "reklamacje zawsze rozpatruje człowiek"
        order = self._orders.get_order(claim["order_id"], Actor(claim["user_id"], "customer"))
        if "error" in order or not order["delivered_at"]:
            return False, "brak danych o dostawie"
        days = (self._today - date.fromisoformat(order["delivered_at"])).days
        if days > RETURN_WINDOW_DAYS:
            return False, f"poza oknem zwrotu ({days} dni)"
        if order["total"] > AUTO_ACCEPT_MAX_TOTAL:
            return False, f"kwota {order['total']:.2f} PLN powyżej limitu {AUTO_ACCEPT_MAX_TOTAL:.0f} PLN"
        return True, f"zwrot w oknie {RETURN_WINDOW_DAYS} dni, kwota {order['total']:.2f} PLN"

    def auto_accept(self, claim_id: str, why: str) -> dict:
        return self._accept(claim_id, "system:rules", why)

    def to_human_gate(self, claim_id: str, recommendation: dict) -> dict:
        return self.transition(
            claim_id, AWAITING, "agent:reviewer",
            f"rekomendacja: {recommendation.get('recommendation', '?')}",
            recommendation_json=json.dumps(recommendation, ensure_ascii=False),
        )

    def log_review_error(self, claim_id: str, error: str) -> None:
        """Błąd auto-review nie gubi zgłoszenia - zostaje w auto_review, a start serwera ponowi review."""
        with self.db.connect() as conn:
            row = self._load(conn, claim_id)
            self._event(conn, claim_id, row["status"], row["status"], "system:auto_review", f"błąd: {error}")

    def unfinished_reviews(self) -> list[str]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT claim_id FROM claims WHERE status IN (?, ?) ORDER BY created_at", (RECEIVED, AUTO_REVIEW)
            ).fetchall()
        return [r["claim_id"] for r in rows]

    # --- kroki grafu: pracownik ---
    def take(self, claim_id: str, actor: Actor) -> dict:
        actor.require("claims:review")
        return self.transition(
            claim_id, UNDER_REVIEW, f"staff:{actor.user_id}", "przejęte do rozpatrzenia",
            assignee_id=actor.user_id,
        )

    def decide(self, claim_id: str, actor: Actor, decision: str, reason: str = "") -> dict:
        actor.require("claims:review")
        if decision not in ("accept", "reject"):
            raise ClaimError("invalid", "Decyzja musi być 'accept' albo 'reject'")
        reason = (reason or "").strip()
        if decision == "reject" and not reason:
            raise ClaimError("invalid", "Odrzucenie wymaga uzasadnienia")
        with self.db.connect() as conn:
            row = self._load(conn, claim_id)
        if row["status"] == UNDER_REVIEW and row["assignee_id"] != actor.user_id:
            raise ClaimError("conflict", f"Zgłoszenie {claim_id} rozpatruje inny pracownik")
        who = f"staff:{actor.user_id}"
        if decision == "accept":
            return self._accept(claim_id, who, reason, decision_reason=reason)
        return self.transition(claim_id, REJECTED, who, reason, decision_reason=reason)

    # --- powiadomienia dla klienta ---
    def pending_notifications(self, user_id: int) -> list[dict]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT id, claim_id, text FROM notifications WHERE user_id = ? AND delivered_at IS NULL ORDER BY id",
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_delivered(self, ids: list[int]) -> None:
        if not ids:
            return
        with self.db.connect() as conn:
            conn.executemany("UPDATE notifications SET delivered_at = ? WHERE id = ?", [(now(), i) for i in ids])
