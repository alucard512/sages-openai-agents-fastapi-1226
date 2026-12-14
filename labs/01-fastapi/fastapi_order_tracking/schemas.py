#!/usr/bin/env python3

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    # Brak session_id oznacza nową rozmowę - serwer wygeneruje identyfikator.
    session_id: str | None = Field(default=None, max_length=64)


class ChatResponse(BaseModel):
    reply: str
    session_id: str


class LoginRequest(BaseModel):
    user_id: int


class User(BaseModel):
    user_id: int
    name: str
    email: str


class Order(BaseModel):
    order_id: int
    user_id: int
    status: str = Field(examples=["wysłane"])
    tracking_id: str | None = Field(default=None, examples=["PL123456789"])


class Tracking(BaseModel):
    carrier: str = Field(examples=["InPost"])
    location: str = Field(examples=["Sortownia Warszawa"])
    eta: str = Field(examples=["jutro"])


class ErrorResponse(BaseModel):
    detail: str
