"""Keep a delay between requests."""

import time
from collections.abc import Callable


class RequestSpacing:
    """Wait so that a request starts at least `delay_seconds` after the previous one ended."""

    def __init__(self, delay_seconds: float) -> None:
        self.delay_seconds = delay_seconds
        self._last_request = 0.0

    def wait(self, sleep: Callable[[float], None] | None = None) -> None:
        """Sleep for what is left of the delay, with `time.sleep` by default."""
        remaining = self.delay_seconds - (time.monotonic() - self._last_request)
        if remaining > 0:
            (sleep or time.sleep)(remaining)

    def mark(self) -> None:
        """Note that a request has just ended."""
        self._last_request = time.monotonic()
