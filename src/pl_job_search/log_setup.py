"""Configure readable CLI logging."""

import sys

import structlog
from structlog.typing import EventDict, WrappedLogger


def _escape_control_characters(
    _logger: WrappedLogger, _method_name: str, event_dict: EventDict
) -> EventDict:
    """Escape unprintable characters, which could change what the terminal shows."""
    for key, value in event_dict.items():
        if isinstance(value, str):
            event_dict[key] = "".join(
                char
                if char.isprintable()
                else char.encode("unicode_escape").decode("ascii")
                for char in value
            )
    return event_dict


def configure_logging() -> None:
    """Configure logging for the application."""
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            _escape_control_characters,
            structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty()),
        ],
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
    )
