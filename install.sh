#!/usr/bin/env bash
set -e

# Windows: UTF-8 w konsoli Pythona (polskie znaki); działa po otwarciu nowego terminala
if command -v setx >/dev/null 2>&1; then
    setx PYTHONUTF8 1
fi
export PYTHONUTF8=1

# macOS/Linux mają zwykle "python3", Windows (Git Bash) – "python"
if command -v python3 >/dev/null 2>&1; then
    PYTHON=python3
else
    PYTHON=python
fi

$PYTHON -m venv .venv

# Windows: .venv/Scripts, macOS/Linux: .venv/bin
if [ -f .venv/Scripts/activate ]; then
    source .venv/Scripts/activate
else
    source .venv/bin/activate
fi

# --prefer-binary: bierz gotowe paczki (wheel) zamiast kompilować ze źródeł
# (np. cryptography nie ma już wheeli dla Maców Intel – kompilacja wymaga Rusta i OpenSSL)
pip install --prefer-binary -r requirements.txt

[ -f .env ] || cp .env.example .env
