#!/usr/bin/env python3

from functools import lru_cache
from typing import Annotated

from dotenv import load_dotenv
from fastapi import Cookie, Depends, HTTPException

from db import Database, get_db_path
from rbac import Actor
from services.container import Services, build_services

load_dotenv()

SESSION_COOKIE = "auth_session"

# Providery zależności (composition root). Trasy zależą tylko od nich,
# a testy podmieniają je przez app.dependency_overrides[provider] = ...


@lru_cache
def get_services() -> Services:
    db = Database(get_db_path())
    db.init()
    return build_services(db)


@lru_cache
def get_confuzilla():
    """Jedno połączenie z serwerem MCP Confuzilla na aplikację (start leniwy, patrz shop_agents/confuzilla.py)."""
    from shop_agents.confuzilla import ConfuzillaHub

    return ConfuzillaHub()


ConfuzillaDep = Annotated[object, Depends(get_confuzilla)]


def get_agent_runner(confuzilla: ConfuzillaDep):
    # Import dopiero tu: agenci czytają OPENAI_MODEL przy imporcie, a testy API podmieniają ten provider.
    from shop_agents.runner import AgentRunner

    return AgentRunner(confuzilla)


def get_reviewer():
    from shop_agents.review import llm_review

    return llm_review


SvcDep = Annotated[Services, Depends(get_services)]
AgentDep = Annotated[object, Depends(get_agent_runner)]
ReviewerDep = Annotated[object, Depends(get_reviewer)]


def get_current_user(
    svc: SvcDep,
    auth_session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> dict:
    # Użytkownika ustalamy wyłącznie po tokenie sesji z ciasteczka (nie po danych od klienta).
    user_id = svc.auth.get_user_id(auth_session)
    user = svc.users.get_user(user_id) if user_id is not None else None
    if user is None:
        raise HTTPException(status_code=401, detail="Zaloguj się, aby kontynuować.")
    return user


CurrentUser = Annotated[dict, Depends(get_current_user)]


def get_actor(user: CurrentUser) -> Actor:
    return Actor(user_id=user["user_id"], role=user["role"])


ActorDep = Annotated[Actor, Depends(get_actor)]
