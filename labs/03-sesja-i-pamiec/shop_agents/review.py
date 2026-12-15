#!/usr/bin/env python3

import json
from collections.abc import Awaitable, Callable

from agents import Runner

from rbac import Actor
from services.claims import AUTO_REVIEW, RECEIVED, ClaimService
from services.orders import OrderService
from shop_agents.agents import make_reviewer

Reviewer = Callable[[dict, dict], Awaitable[dict]]


async def llm_review(claim: dict, order: dict) -> dict:
    """Agent `reviewer` (output_type) wydaje rekomendację dla pracownika - bez narzędzi i bez prawa decyzji."""
    payload = {
        "zgloszenie": {k: claim[k] for k in ("claim_id", "kind", "reason", "order_id")},
        "zamowienie": {k: order.get(k) for k in ("item", "total", "status", "delivered_at")},
    }
    result = await Runner.run(make_reviewer(), json.dumps(payload, ensure_ascii=False))
    return result.final_output.model_dump()


async def run_auto_review(
    claims: ClaimService, orders: OrderService, claim_id: str, reviewer: Reviewer = llm_review
) -> dict | None:
    """Krok grafu: received -> auto_review -> accepted (reguły) albo awaiting_human_review (rekomendacja LLM).

    Odporne na błędy: wyjątek zostaje w zdarzeniach, a zgłoszenie w auto_review - start serwera ponowi review.
    Zwraca zgłoszenie po kroku albo None przy błędzie.
    """
    try:
        claim = claims.get_internal(claim_id)
        if claim["status"] == RECEIVED:
            claim = claims.start_auto_review(claim_id)
        elif claim["status"] != AUTO_REVIEW:
            return claim  # ktoś już je przetworzył
        accept, why = claims.check_auto_accept(claim)
        if accept:
            return claims.auto_accept(claim_id, why)
        order = orders.get_order(claim["order_id"], Actor(claim["user_id"], "customer"))
        recommendation = await reviewer(claim, order)
        recommendation["flags"] = [*recommendation.get("flags", []), f"reguły: {why}"]
        return claims.to_human_gate(claim_id, recommendation)
    except Exception as exc:  # noqa: BLE001 - zadanie w tle nie może zgubić zgłoszenia ani zabić serwera
        claims.log_review_error(claim_id, repr(exc))
        return None


async def resume_unfinished(claims: ClaimService, orders: OrderService, reviewer: Reviewer = llm_review) -> None:
    """Po restarcie serwera: dokończ review zgłoszeń, które utknęły w received / auto_review."""
    for claim_id in claims.unfinished_reviews():
        await run_auto_review(claims, orders, claim_id, reviewer)
