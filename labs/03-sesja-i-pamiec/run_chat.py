#!/usr/bin/env python3

import argparse
import asyncio
import json  # noqa: F401 - używane po odkomentowaniu logów na końcu

from dotenv import load_dotenv

load_dotenv()

from db import Database, get_db_path  # noqa: E402
from services.container import build_services  # noqa: E402
from shop_agents.review import run_auto_review  # noqa: E402
from shop_agents.runner import AgentRunner  # noqa: E402
from shop_agents.turn import finish_turn, prepare_context, session_for  # noqa: E402

# CLI: rozmowa w terminalu z pamięcią (ta sama baza SQLite co serwer).
#   python run_chat.py --user 1                # nowy czat klienta u1
#   python run_chat.py --user 1 --chat <id>    # wznowienie czatu (sesja i fakty z bazy)
parser = argparse.ArgumentParser(description="Czat z asystentem sklepu w terminalu")
parser.add_argument("--user", type=int, default=1, help="user_id: 1-3 klienci, 101-102 pracownicy")
parser.add_argument("--chat", default=None, help="id istniejącego czatu (domyślnie nowy)")
args = parser.parse_args()


async def main() -> None:
    db = Database(get_db_path())
    db.init()
    svc = build_services(db)
    user = svc.users.get_user(args.user)
    if user is None:
        raise SystemExit(f"Nieznany użytkownik {args.user}")
    chat_id = args.chat or svc.chats.create(user["user_id"])["chat_id"]
    runner = AgentRunner()
    print(f"Zalogowano: {user['name']} ({user['role']}), czat {chat_id}. Pusty wiersz kończy.")

    while message := input("> ").strip():
        ctx = prepare_context(svc, user, chat_id)
        reply = await runner.run(ctx, message)
        finish_turn(ctx, message, reply)
        user = {**user, **ctx.user}  # preferencje zmienione w tej turze
        print(reply)
        for claim_id in ctx.new_claims:  # w serwerze to zadanie w tle, tutaj od razu
            claim = await run_auto_review(svc.claims, svc.orders, claim_id)
            print(f"[auto-review {claim_id}: {claim['status'] if claim else 'błąd'}]")

    # Odkomentuj, aby zobaczyć logi całej rozmowy (wejście, wywołania narzędzi, odpowiedzi):
    # print("\n--- Elementy rozmowy ---")
    # items = await session_for(svc, user["user_id"], chat_id).get_items()
    # print(json.dumps(items, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
