#!/usr/bin/env python3

import contextvars
import os
from dataclasses import dataclass, field

import httpx
from agents import set_default_openai_client
from openai import AsyncOpenAI


@dataclass
class RunStats:
    """Liczniki jednego przebiegu - dostępne przez ContextVar w całym drzewie zadań asyncio."""

    rate_limited: int = 0
    events: list[dict] = field(default_factory=list)


current_stats: contextvars.ContextVar[RunStats | None] = contextvars.ContextVar("stats", default=None)
GLOBAL_429: list[dict] = []


async def _on_response(response: httpx.Response) -> None:
    if response.status_code != 429:
        return
    h = response.headers
    event = {
        "retry_after": h.get("retry-after"),
        "limit_requests": h.get("x-ratelimit-limit-requests"),
        "remaining_requests": h.get("x-ratelimit-remaining-requests"),
        "limit_tokens": h.get("x-ratelimit-limit-tokens"),
        "remaining_tokens": h.get("x-ratelimit-remaining-tokens"),
    }
    GLOBAL_429.append(event)
    stats = current_stats.get()
    if stats is not None:
        stats.rate_limited += 1
        stats.events.append(event)


def install_429_logging() -> None:
    """Klient OpenAI ponawia 429 po cichu - ten hook liczy każdą próbę zakończoną 429."""
    http_client = httpx.AsyncClient(event_hooks={"response": [_on_response]}, timeout=120)
    client = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"], http_client=http_client)
    set_default_openai_client(client, use_for_tracing=False)
