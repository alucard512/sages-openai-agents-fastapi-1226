#!/usr/bin/env python3

# Uruchamia serwer MCP w trybie stdio niezależnie od bieżącego katalogu (do `claude mcp add --transport stdio`).
from shop_mcp.__main__ import main

if __name__ == "__main__":
    main()
