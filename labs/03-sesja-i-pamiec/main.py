#!/usr/bin/env python3

from pathlib import Path

import uvicorn
from dotenv import load_dotenv

load_dotenv()

# Ten plik tylko uruchamia serwer - aplikacja FastAPI jest w app.py (jak w lab 01).
APP_DIR = Path(__file__).parent

if __name__ == "__main__":
    # reload wymaga przekazania aplikacji jako import string ("moduł:obiekt"); baza w data/ nie wyzwala przeładowań.
    uvicorn.run(
        "app:app",
        host="127.0.0.1",
        port=9000,
        reload=True,
        app_dir=str(APP_DIR),
        reload_dirs=[str(APP_DIR)],
        reload_includes=["*.py", "*.html", "*.js"],
        reload_excludes=["main.py", "data/*"],
        # Front odpytuje API i trzyma strumienie SSE - bez limitu reload czekał na zamknięcie tych połączeń.
        timeout_graceful_shutdown=2,
    )
