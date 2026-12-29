import tempfile
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from src.assess_cli import main
from src.domain import Assessment, Offer
from src.infra.storage import JsonlStore
from tests.integration.assess_fakes import (
    Pdf,
    Run,
    decision,
    error_response,
    fallback_limit,
    offer,
    response,
)

pytestmark = pytest.mark.usefixtures("clock")


def answers(*items: dict[str, object]) -> httpx.Response:
    """Return a Decisions API response with the answers."""
    return httpx.Response(
        200,
        json={"answers": list(items)},
        request=httpx.Request("POST", "https://api.openai.com/v1/decisions"),
    )


@pytest.mark.parametrize(
    "answer",
    [
        decision(5),
        answers({"name": "match", "type": "score", "score": 1, "confidence": 2}),
        answers({"name": "match", "type": "choice"}),
        answers(),
    ],
)
def test_invalid_score_skips_offer(run: Run, answer: httpx.Response) -> None:
    JsonlStore(run.offers, Offer).write([offer("one"), offer("two")])
    run.post(answer, decision())
    assert run.main() == 1
    assert run.saved_urls() == [offer("two").url]


def test_invalid_fallback_answer_skips_offer(run: Run) -> None:
    JsonlStore(run.offers, Offer).write([offer("one"), offer("two")])
    message = {"type": "message", "content": [{"type": "output_text"}]}
    message["content"][0]["text"] = "not json"
    invalid = httpx.Response(
        200,
        json={"output": [message]},
        request=httpx.Request("POST", "https://api.openai.com/v1/responses"),
    )
    run.post(fallback_limit(), invalid, response())
    assert run.main() == 1
    assert run.saved_urls() == [offer("two").url]


@pytest.mark.parametrize(
    "failure", [error_response(500), httpx.ConnectError("no network")]
)
def test_http_error_ends_run(run: Run, failure: httpx.Response | Exception) -> None:
    JsonlStore(run.offers, Offer).write([offer("one"), offer("two")])
    http = run.post(failure)
    assert run.main() == 1
    http.assert_called_once()
    assert run.shortlist.exists()


def test_retries_end_after_five_attempts(run: Run) -> None:
    limit = error_response(429, "rate_limit_exceeded", "1")
    http = run.post(*[limit] * 5, response())
    assert run.main() == 0
    assert http.call_count == 6
    assert http.call_args.args[0].endswith("/v1/responses")

    run.history.unlink()
    http = run.post(*[error_response(503)] * 5)
    assert run.main() == 1
    assert http.call_count == 5
    assert not run.history.exists()


def test_missing_api_key_fails(run: Run) -> None:
    run.monkeypatch.delenv("OPENAI_API_KEY")
    http = run.post()
    assert run.main() == 1
    http.assert_not_called()


def test_unretryable_decisions_limit_uses_responses_for_remaining_offers() -> None:
    limit = httpx.Response(
        429,
        headers={"Retry-After": "1800"},
        json={"error": {"code": "rate_limit_exceeded", "message": "limit reached"}},
        request=httpx.Request("POST", "https://api.openai.com/v1/decisions"),
    )
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        offers = root / "offers.jsonl"
        history = root / "assessments.jsonl"
        JsonlStore(offers, Offer).write([offer("one"), offer("two")])
        cv = root / "cv.pdf"
        cv.write_bytes(b"CV")
        with (
            patch(
                "sys.argv",
                [
                    "assess",
                    str(offers),
                    str(cv),
                    str(history),
                    str(root / "shortlist.csv"),
                    "--max-required-years",
                    "5",
                ],
            ),
            patch("src.infra.cv.pdf_reader.PdfReader", return_value=Pdf()),
            patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}),
            patch(
                "httpx.post",
                side_effect=[limit, response(), response()],
            ) as http,
        ):
            assert main() == 0
        assert len(JsonlStore(history, Assessment).read()) == 2
        assert [call.args[0].rsplit("/", 1)[-1] for call in http.call_args_list] == [
            "decisions",
            "responses",
            "responses",
        ]
        for call in http.call_args_list[1:]:
            assert "more than 5 years" in call.kwargs["json"]["input"][0]["content"]


def test_quota_error_keeps_history_for_next_run() -> None:
    quota = httpx.Response(
        429,
        json={"error": {"code": "credit_balance_exhausted"}},
        request=httpx.Request("POST", "https://api.openai.com/v1/decisions"),
    )
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        offers = root / "offers.jsonl"
        history = root / "assessments.jsonl"
        JsonlStore(offers, Offer).write([offer("one"), offer("two")])
        cv = root / "cv.pdf"
        cv.write_bytes(b"CV")
        with (
            patch(
                "sys.argv",
                [
                    "assess",
                    str(offers),
                    str(cv),
                    str(history),
                    str(root / "shortlist.csv"),
                ],
            ),
            patch("src.infra.cv.pdf_reader.PdfReader", return_value=Pdf()),
            patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}),
            patch("httpx.post", return_value=quota) as http,
        ):
            assert main() == 1
        http.assert_called_once()
        assert not history.exists()


@pytest.mark.parametrize("error_code", ["slow_down", "rate_limit_exceeded"])
def test_temporary_rate_limit_retries_and_saves_result(error_code: str) -> None:
    retry = httpx.Response(
        429,
        headers={"Retry-After": "3"},
        json={"error": {"code": error_code}},
        request=httpx.Request("POST", "https://api.openai.com/v1/decisions"),
    )
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        offers = root / "offers.jsonl"
        history = root / "assessments.jsonl"
        JsonlStore(offers, Offer).write([offer("one")])
        cv = root / "cv.pdf"
        cv.write_bytes(b"CV")
        with (
            patch(
                "sys.argv",
                [
                    "assess",
                    str(offers),
                    str(cv),
                    str(history),
                    str(root / "shortlist.csv"),
                ],
            ),
            patch("src.infra.cv.pdf_reader.PdfReader", return_value=Pdf()),
            patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}),
            patch(
                "httpx.post",
                side_effect=[retry, decision()],
            ) as http,
            patch("time.sleep") as sleep,
            patch("random.uniform", return_value=0),
        ):
            assert main() == 0
        assert len(JsonlStore(history, Assessment).read()) == 1
        assert http.call_count == 2
        assert sleep.call_args_list[0].args == (3,)


def body(text: str) -> httpx.Response:
    """Return a successful answer with the text as body."""
    return httpx.Response(
        200,
        text=text,
        request=httpx.Request("POST", "https://api.openai.com/v1/decisions"),
    )


@pytest.mark.parametrize("text", ["[]", '"text"', "not json"])
@pytest.mark.parametrize(
    ("before", "second"), [([], decision()), ([fallback_limit()], response())]
)
def test_response_that_is_not_an_object_skips_offer(
    run: Run,
    capsys: pytest.CaptureFixture[str],
    text: str,
    before: list[httpx.Response],
    second: httpx.Response,
) -> None:
    JsonlStore(run.offers, Offer).write([offer("one"), offer("two")])
    run.post(*before, body(text), second)

    assert run.main() == 1

    assert run.saved_urls() == [offer("two").url]
    assert "Traceback" not in capsys.readouterr().err
