#!/usr/bin/env python3

from pathlib import Path

import uvicorn
from dotenv import load_dotenv

load_dotenv()

# Ten plik tylko uruchamia serwer - aplikacja FastAPI jest w app.py.
# Dzięki temu proces uruchamiający (spawn przy reloadzie) nie importuje FastAPI ani agenta,
# a zmiany w main.py nie przeładowują serwera.
APP_DIR = Path(__file__).parent

if __name__ == "__main__":
    # reload wymaga przekazania aplikacji jako import string ("moduł:obiekt").
    uvicorn.run(
        "app:app",
        host="127.0.0.1",
        port=9000,
        reload=True,
        app_dir=str(APP_DIR),
        reload_dirs=[str(APP_DIR)],
        reload_excludes=["main.py"],
    )
