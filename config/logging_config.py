"""
Structured logging configuration using structlog.

All structured logs (structlog, httpx, openai, langsmith) are written
exclusively to a rotating log file under logs/auin.log.
The terminal remains clean — only print() output is visible there.
"""
import logging
import logging.handlers
import sys
from pathlib import Path

import structlog

from config.settings import settings

# ── Log file location ──────────────────────────────────────────────────────────
LOG_DIR = Path("logs")
LOG_FILE = LOG_DIR / "auin.log"


def configure_logging() -> None:
    """
    Route all logs to logs/auin.log.
    Terminal receives nothing from the logging system.
    """
    LOG_DIR.mkdir(exist_ok=True)

    log_level = getattr(logging, settings.log_level.upper(), logging.INFO)

    # ── Rotating file handler ──────────────────────────────────────────────────
    file_handler = logging.handlers.RotatingFileHandler(
        LOG_FILE,
        maxBytes=10 * 1024 * 1024,   # 10 MB per file
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(log_level)
    file_handler.setFormatter(logging.Formatter("%(message)s"))

    # ── Root logger: file only, no stderr/stdout ───────────────────────────────
    root = logging.getLogger()
    root.setLevel(log_level)
    # Remove any existing handlers (e.g. default StreamHandler to stderr)
    root.handlers.clear()
    root.addHandler(file_handler)

    # ── Silence noisy third-party loggers ─────────────────────────────────────
    # These produce the "HTTP Request: POST https://api.openai.com/..." lines
    for noisy in ("httpx", "httpcore", "openai", "langsmith", "urllib3",
                  "asyncio", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    # ── structlog processors ───────────────────────────────────────────────────
    shared_processors = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
    ]

    # Production → compact JSON in log file; development → readable text (no ANSI)
    if settings.app_env == "production":
        processors = shared_processors + [structlog.processors.JSONRenderer()]
    else:
        processors = shared_processors + [
            structlog.dev.ConsoleRenderer(colors=False)  # no ANSI codes in file
        ]

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.BoundLogger:
    """Get a named structlog logger."""
    return structlog.get_logger(name)
