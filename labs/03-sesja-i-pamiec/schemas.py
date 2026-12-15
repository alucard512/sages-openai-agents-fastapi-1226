#!/usr/bin/env python3

from typing import Literal

from pydantic import BaseModel, Field


class ConfuzillaToggle(BaseModel):
    enabled: bool


class LoginRequest(BaseModel):
    user_id: int


class UserListItem(BaseModel):
    user_id: int
    login: str
    name: str
    email: str
    role: str


class Me(UserListItem):
    lang: str
    tone: str
    verbosity: str
    notify_channel: str
    permissions: list[str]


class PreferencesPatch(BaseModel):
    lang: Literal["pl", "en"] | None = None
    tone: Literal["formalny", "swobodny"] | None = None
    verbosity: Literal["krótko", "szczegółowo"] | None = None
    notify_channel: Literal["email", "sms", "brak"] | None = None


class Chat(BaseModel):
    chat_id: str
    title: str
    created_at: str
    updated_at: str


class ChatDetail(Chat):
    items: list[dict]  # kind: message | tool_call | tool_output (D17)
    facts: dict


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class ChatResponse(BaseModel):
    reply: str
    chat_id: str
    facts: dict
    tool_calls: list[str]
    notifications: list[str] = []  # zmiany statusów zgłoszeń doręczone w tej turze


class Claim(BaseModel):
    claim_id: str
    user_id: int
    order_id: int
    kind: str
    reason: str
    status: str
    status_label: str
    assignee_id: int | None = None
    recommendation: dict | None = None
    decision_reason: str | None = None
    refunded: float = 0.0
    created_at: str
    updated_at: str


class ClaimDetail(Claim):
    events: list[dict]


class DecisionRequest(BaseModel):
    decision: Literal["accept", "reject"]
    reason: str = ""


class SearchHit(BaseModel):
    chat_id: str
    title: str
    user_id: int
    role: str
    created_at: str
    snippet: str


class ErrorResponse(BaseModel):
    detail: str
