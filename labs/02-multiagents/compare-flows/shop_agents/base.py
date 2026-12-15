#!/usr/bin/env python3

import os

from agents import RunContextWrapper
from dotenv import load_dotenv

from shop_agents.context import UserContext

load_dotenv()

# Jeden model dla wszystkich agentów - porównujemy orkiestrację, nie modele.
MODEL = os.environ["OPENAI_MODEL"]


def instructions(base: str, extra: str = ""):
    """Dynamiczne instrukcje: treść bazowa + dane klienta z kontekstu + dopiski workflow."""

    def build(ctx: RunContextWrapper[UserContext], agent) -> str:
        user = ctx.context.users.get_user(ctx.context.user_id)
        text = f"{base}\n\nKlient: {user['name']} ({user['email']})."
        return f"{text}\n\n{extra}" if extra else text

    return build
