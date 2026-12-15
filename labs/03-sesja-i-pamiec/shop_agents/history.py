#!/usr/bin/env python3


def _text(content) -> str:
    """Treść elementu: zwykły string albo lista części (input_text / output_text)."""
    if isinstance(content, str):
        return content
    return "".join(part.get("text", "") for part in content or [] if isinstance(part, dict))


def to_ui_items(items: list[dict]) -> list[dict]:
    """Elementy SQLiteSession -> lista dla frontu (D17): wiadomości + wywołania narzędzi (zwijane po stronie UI).

    kind: message | tool_call | tool_output. Elementy rozumowania modelu pomijamy.
    """
    ui: list[dict] = []
    for item in items:
        kind = item.get("type")
        if kind == "function_call":
            ui.append({
                "kind": "tool_call", "name": item.get("name"),
                "arguments": item.get("arguments"), "call_id": item.get("call_id"),
            })
        elif kind == "function_call_output":
            ui.append({"kind": "tool_output", "call_id": item.get("call_id"), "output": item.get("output")})
        elif item.get("role") in ("user", "assistant") and kind in (None, "message"):
            text = _text(item.get("content"))
            if text:
                ui.append({"kind": "message", "role": item["role"], "text": text})
    return ui
