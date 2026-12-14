#!/usr/bin/env python3

import os
from functools import lru_cache
from typing import Annotated

from agents import Model, OpenAIChatCompletionsModel
from dotenv import load_dotenv
from fastapi import Cookie, Depends, HTTPException
from openai import AsyncOpenAI

from agent import AgentRunner, ChatAgent
from services import OrderService, UserRepository
from session import AuthSessionStore, HistoryStore

load_dotenv()

SESSION_COOKIE = "auth_session"

# Providery zależności (composition root). Trasy zależą tylko od nich,
# a testy podmieniają je przez app.dependency_overrides[provider] = ...
# lru_cache daje singleton na proces - stan (sesje, historie) żyje tak jak wcześniej.


@lru_cache
def get_user_repo() -> UserRepository:
    return UserRepository()


@lru_cache
def get_order_service() -> OrderService:
    return OrderService()


@lru_cache
def get_auth_sessions() -> AuthSessionStore:
    return AuthSessionStore()


@lru_cache
def get_histories() -> HistoryStore:
    return HistoryStore()


def get_openai_model() -> str:
    # Model OpenAI - SDK sam tworzy klienta z OPENAI_API_KEY.
    return os.environ["OPENAI_MODEL"]


@lru_cache
def get_ollama_model() -> Model:
    # Alternatywny model: lokalna Ollama przez jej API zgodne z OpenAI (/v1).
    # Ollama nie sprawdza klucza, ale klient OpenAI wymaga jakiejkolwiek wartości.
    # Używamy Chat Completions, bo Ollama nie obsługuje w pełni Responses API.
    client = AsyncOpenAI(
        base_url=os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
        api_key="ollama",
    )
    return OpenAIChatCompletionsModel(
        model=os.environ.get("OLLAMA_MODEL", "bielik-4.5b-tools:latest"),
        openai_client=client,
    )


def get_model() -> str | Model:
    # Wybór modelu: MODEL_PROVIDER=ollama -> lokalna Ollama, w pozostałych przypadkach OpenAI.
    # Testy mogą podmienić get_model (albo od razu get_agent_runner).
    if os.environ.get("MODEL_PROVIDER", "openai").lower() == "ollama":
        return get_ollama_model()
    return get_openai_model()


def get_agent_runner(
    orders: Annotated[OrderService, Depends(get_order_service)],
    model: Annotated[str | Model, Depends(get_model)],
) -> ChatAgent:
    # Runner jest bezstanowy (tani w tworzeniu), więc bez cache - za to dostaje OrderService
    # i model z grafu zależności, a podmiana get_order_service / get_model działa też na agenta.
    # Konfigurację czytamy dopiero w providerach - po podmianie testy nie potrzebują
    # ani OPENAI_MODEL, ani klucza API.
    return AgentRunner(model=model, orders=orders)


UserRepoDep = Annotated[UserRepository, Depends(get_user_repo)]
OrderServiceDep = Annotated[OrderService, Depends(get_order_service)]
AuthSessionsDep = Annotated[AuthSessionStore, Depends(get_auth_sessions)]
HistoriesDep = Annotated[HistoryStore, Depends(get_histories)]
AgentDep = Annotated[ChatAgent, Depends(get_agent_runner)]


def get_current_user(
    sessions: AuthSessionsDep,
    users: UserRepoDep,
    auth_session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> dict:
    # Użytkownika ustalamy wyłącznie po tokenie sesji z ciasteczka (nie po danych od klienta).
    user_id = sessions.get_user_id(auth_session)
    user = users.get(user_id) if user_id is not None else None
    if user is None:
        raise HTTPException(status_code=401, detail="Zaloguj się, aby kontynuować.")
    return user


CurrentUser = Annotated[dict, Depends(get_current_user)]
