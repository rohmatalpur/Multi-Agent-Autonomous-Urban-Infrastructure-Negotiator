"""
Base utilities for AUIN sensor/API tools.

Provides:
  - MOCK_MODE flag — when True, all tools return realistic mock data instead of
    hitting live APIs. Controlled by environment variable AUIN_MOCK_TOOLS=1.
  - TOOL_TIMEOUT — seconds before a live tool call times out (default 5s).
  - tool_error_handler — decorator that catches tool exceptions and returns a
    structured error dict so the LLM can reason about unavailable sensors.
"""
import functools
import os
from typing import Any, Callable

MOCK_MODE: bool = os.environ.get("AUIN_MOCK_TOOLS", "1").lower() in ("1", "true", "yes")
TOOL_TIMEOUT: int = int(os.environ.get("AUIN_TOOL_TIMEOUT", "5"))


def tool_error_handler(fn: Callable) -> Callable:
    """
    Decorator: catch any exception in a tool and return a structured error dict.

    The LLM receives {"error": "<message>", "tool": "<name>"} and can decide
    how to proceed without crashing the graph.
    """
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            return {
                "error": str(exc),
                "tool": fn.__name__,
                "status": "unavailable",
            }
    return wrapper
