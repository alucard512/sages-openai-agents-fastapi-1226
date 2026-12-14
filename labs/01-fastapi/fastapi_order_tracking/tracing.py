#!/usr/bin/env python3

from datetime import datetime

from agents import set_trace_processors, set_tracing_disabled, add_trace_processor
from agents.tracing import Span, Trace, TracingProcessor
from dotenv import load_dotenv

load_dotenv()


class ModelCallLogger(TracingProcessor):
    """Centralny log wywołań modelu - jeden procesor widzi każde wywołanie każdego agenta.

    Tag użytkownika bierzemy z metadanych śladu (RunConfig.trace_metadata), więc żaden agent
    ani narzędzie nie musi wiedzieć, że jest logowane."""

    def on_span_end(self, span: Span) -> None:
        data = span.span_data
        # "response" - Responses API (OpenAI), "generation" - Chat Completions (np. Ollama).
        if data.type == "response":
            response = data.response
            model = getattr(response, "model", None)
            usage = getattr(response, "usage", None)
            tokens = (usage.input_tokens, usage.output_tokens) if usage else (None, None)
        elif data.type == "generation":
            model = data.model
            usage = data.usage or {}
            tokens = (usage.get("input_tokens"), usage.get("output_tokens"))
        else:
            return

        user_id = (span.trace_metadata or {}).get("user_id", "-")
        duration = ""
        if span.started_at and span.ended_at:
            seconds = (
                datetime.fromisoformat(span.ended_at) - datetime.fromisoformat(span.started_at)
            ).total_seconds()
            duration = f" {seconds:.2f}s"
        print(f"[model-call] user_id={user_id} model={model} tokens(in/out)={tokens}{duration}")

    # Pozostałe metody interfejsu są wymagane, ale tu nic nie robią.
    def on_trace_start(self, trace: Trace) -> None: ...
    def on_trace_end(self, trace: Trace) -> None: ...
    def on_span_start(self, span: Span) -> None: ...
    def shutdown(self) -> None: ...
    def force_flush(self) -> None: ...


def setup_tracing() -> None:
    """Wywołaj raz przy starcie aplikacji."""
    # OPENAI_AGENTS_DISABLE_TRACING=1 wyłącza śledzenie globalnie - tu je włączamy z powrotem.
    # set_tracing_disabled(False)
    
    # set_trace_processors ZASTĘPUJE domyślny eksport do OpenAI - dane zostają lokalnie.
    # (add_trace_processor dodałoby procesor obok domyślnego eksportu.)
    # set_trace_processors([ModelCallLogger()])
    add_trace_processor(ModelCallLogger())
