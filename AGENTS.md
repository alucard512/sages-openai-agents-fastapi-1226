# AGENTS.md

Training project: building agents with the OpenAI Agents SDK and FastAPI (Sages course).
Lab scripts live in `labs/` (e.g. `labs/01-fundamenty/`). Code comments, prompts and
user-facing strings in the labs are written in Polish; keep that style.

## Setup

- `./install.sh` creates `.venv`, installs `requirements.txt` and copies `.env.example` to `.env`.
- Windows uses `.venv/Scripts`, macOS/Linux uses `.venv/bin`. Shell is Git Bash on Windows.
- Dependencies: `openai`, `openai-agents`, `python-dotenv`, `fastapi[standard]`.
- Verify the environment: `python labs/01-fundamenty/check_env.py` (prints `OK`).

## Python script conventions

Every script in `labs/` must:

1. Start with the shebang `#!/usr/bin/env python3`.
2. Call `load_dotenv()` (from `dotenv`) right after the imports, before reading any
   environment variable or creating an OpenAI client.
3. Read config from the environment, never hardcode secrets:
   `OPENAI_API_KEY`, `OPENAI_MODEL` (use `os.environ["OPENAI_MODEL"]`).
4. End with a step that prints the logs of the whole conversation (all items: user input,
   tool calls and their outputs, assistant messages) with indent. It is **commented out by
   default** so the user can uncomment it to see the logs. Add a Polish comment above it
   explaining that.

Template:

```python
#!/usr/bin/env python3

import os

from dotenv import load_dotenv

load_dotenv()

model = os.environ["OPENAI_MODEL"]
```

Logging step for Agents SDK scripts (add `import json` at the top):

```python
# Odkomentuj, aby zobaczyć logi całej rozmowy (wejście, wywołania narzędzi, odpowiedzi):
# print("\n--- Elementy rozmowy ---")
# print(json.dumps(result.to_input_list(), indent=2, ensure_ascii=False))
```

For plain Responses API scripts, print the history list the same way (`json.dumps(history, ...)`).

Reference scripts: `labs/01-fundamenty/chat_openai.py` (plain Responses API),
`labs/01-fundamenty/simple_agent.py` (Agents SDK).

## Environment

- `.env` is local and git-ignored; never commit it or print its values.
  Add new variables to `.env.example` as well.
- `OPENAI_AGENTS_DISABLE_TRACING=1` is set by default.

## Agent rules

- Do not load or invoke Python skills (e.g. python/pip/venv helper skills) for work in this repo.
  Use the shell and the conventions above directly.
- Keep scripts small and self-contained, one concept per lab file.
- use AskUserQuestions tool to ask if user wants you to run/verify generated lab code and if commit afterwards - do what user selected
