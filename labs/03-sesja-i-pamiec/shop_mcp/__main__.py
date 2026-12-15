#!/usr/bin/env python3

"""Wariant stdio serwera MCP: `python -m shop_mcp` (uruchamiany przez Claude Code jako proces potomny).

Tożsamość: token osobisty w zmiennej SHOP_MCP_TOKEN (utworzony na /mcp-tokens.html), sprawdzany przy każdym wywołaniu.
Stdout jest zarezerwowany dla protokołu - komunikaty idą na stderr.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # uruchomienie spoza katalogu laba

from dotenv import load_dotenv

load_dotenv()


def main() -> None:
    from deps import get_reviewer, get_services
    from shop_mcp.identity import ShopContext
    from shop_mcp.server import build_mcp_server, public_url

    token = os.environ.get("SHOP_MCP_TOKEN")
    if not token:
        sys.exit("Brak zmiennej SHOP_MCP_TOKEN - utwórz token na /mcp-tokens.html i podaj go w --env.")
    shop = ShopContext(get_svc=get_services, get_reviewer=get_reviewer, public_url=public_url(), stdio_token=token)
    if shop.tokens.verify(token) is None:
        sys.exit("Token SHOP_MCP_TOKEN jest nieprawidłowy, wygasł albo został unieważniony.")
    build_mcp_server(shop, http=False).run("stdio")


if __name__ == "__main__":
    main()
