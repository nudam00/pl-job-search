"""Offers, OpenAI answers and assessment runs shared by the integration tests."""

import json
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest

from pl_job_search.cli import main
from pl_job_search.domain import Assessment, Offer
from pl_job_search.infra.storage import JsonlStore


def offer(name: str) -> Offer:
    """Return a Just Join IT offer named after the argument."""
    return Offer(
        url=f"https://justjoin.it/job-offer/{name}",
        title=f"{name} engineer",
        company="Example",
        location="Remote",
        date_posted="2026-10-14",
        valid_through=None,
        employment_type=None,
        description=f"{name} work",
        salary=None,
        source_url="https://justjoin.it/job-offers/all-locations/ai",
    )


def decision(score: float = 3.2) -> httpx.Response:
    """Return a Decisions API answer with the score."""
    return httpx.Response(
        200,
        json={
            "answers": [
                {
                    "name": "match",
                    "type": "score",
                    "score": score,
                    "confidence": 0.8,
                }
            ]
        },
        request=httpx.Request("POST", "https://api.openai.com/v1/decisions"),
    )


def response(score: float = 3.2) -> httpx.Response:
    """Return a Responses API answer with the score."""
    return httpx.Response(
        200,
        json={
            "output": [
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": json.dumps({"score": score, "confidence": 0.8}),
                        }
                    ],
                }
            ]
        },
        request=httpx.Request("POST", "https://api.openai.com/v1/responses"),
    )


def write_records(path: Path, records: list[Offer]) -> None:
    """Replace the JSONL file with the records."""
    lines = (json.dumps(asdict(record)) + "\n" for record in records)
    path.write_text("".join(lines), encoding="utf-8")


class Pdf:
    """Stands for a PDF reader of a one-page CV."""

    pages = [type("Page", (), {"extract_text": lambda _self: "Python CV"})()]


def error_response(
    status: int, code: str = "", retry_after: str | None = None
) -> httpx.Response:
    """Return an OpenAI error answer."""
    return httpx.Response(
        status,
        headers={"Retry-After": retry_after} if retry_after else {},
        json={"error": {"code": code}},
        request=httpx.Request("POST", "https://api.openai.com/v1/decisions"),
    )


def fallback_limit() -> httpx.Response:
    """Return a rate limit too long to wait for, which starts the fallback."""
    return error_response(429, "rate_limit_exceeded", "1800")


class Run:
    """An assessment run on files in a temporary directory."""

    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.offers = root / "offers.jsonl"
        self.history = root / "assessments.jsonl"
        self.shortlist = root / "shortlist.csv"
        self.cv = root / "cv.pdf"
        self.cv.write_bytes(b"CV")
        self.monkeypatch = monkeypatch
        write_records(self.offers, [offer("one")])
        monkeypatch.setenv("OPENAI_API_KEY", "test-key")
        monkeypatch.setattr(
            "pl_job_search.infra.cv.pdf_reader.PdfReader", lambda _path: Pdf()
        )

    def main(self, *options: str) -> int:
        """Run the `assess` command on the run's files."""
        paths = [self.offers, self.cv, self.history, self.shortlist]
        return main(["assess", *map(str, paths), *options])

    def post(self, *answers: httpx.Response | BaseException) -> Mock:
        """Replace `httpx.post` with a mock that gives the answers in turn."""
        http = Mock(side_effect=answers)
        self.monkeypatch.setattr(httpx, "post", http)
        return http

    def saved_urls(self) -> list[str]:
        """Return the URLs of the offers in the history."""
        return [a.url for a in JsonlStore(self.history, Assessment).read()]
