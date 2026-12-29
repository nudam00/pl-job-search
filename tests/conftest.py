"""Fakes shared by the integration tests."""

import functools
import time
from pathlib import Path

import httpx
import pytest
import structlog

from tests.integration.assess_fakes import Run


class FakeClock:
    """A clock that moves only when the code under test sleeps."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        """Return the fake time."""
        return self.now

    def sleep(self, seconds: float) -> None:
        """Record the wait and advance the fake time."""
        self.sleeps.append(seconds)
        self.now += seconds


class FakeSite:
    """Serve prepared responses to every HTTP client and record the requests."""

    def __init__(self) -> None:
        self.pages: dict[str, httpx.Response | list[httpx.Response]] = {}
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        """Answer a request with its prepared response and record it."""
        self.requests.append(request)
        url = request.url
        key = str(url.copy_with(query=None) if request.method == "POST" else url)
        if key not in self.pages:
            msg = f"Unexpected request: {request.method} {url}"
            raise AssertionError(msg)
        page = self.pages[key]
        response = page.pop(0) if isinstance(page, list) else page
        return httpx.Response(
            response.status_code, headers=response.headers, content=response.content
        )


@pytest.fixture(autouse=True)
def _default_logging() -> None:
    """Drop the logging set up by an earlier command, which writes to a stream that pytest has closed."""
    structlog.reset_defaults()


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    """Replace the monotonic clock and sleeping with a fake."""
    fake = FakeClock()
    monkeypatch.setattr(time, "monotonic", fake.monotonic)
    monkeypatch.setattr(time, "sleep", fake.sleep)
    return fake


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> FakeSite:
    """Connect every new HTTP client to a fake site."""
    fake = FakeSite()
    client = functools.partial(httpx.Client, transport=httpx.MockTransport(fake.handle))
    monkeypatch.setattr(httpx, "Client", client)
    return fake


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Run:
    """Prepare the files and fakes for an assessment run."""
    return Run(tmp_path, monkeypatch)
