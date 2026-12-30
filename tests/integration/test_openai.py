import random

import httpx
import pytest

from tests.integration.assess_fakes import (
    Run,
    decision,
    error_response,
    fallback_limit,
    offer,
    response,
    write_records,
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
    write_records(run.offers, [offer("one"), offer("two")])
    run.post(answer, decision())
    assert run.main() == 1
    assert run.saved_urls() == [offer("two").url]


def test_invalid_fallback_answer_skips_offer(run: Run) -> None:
    write_records(run.offers, [offer("one"), offer("two")])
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
    write_records(run.offers, [offer("one"), offer("two")])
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


def test_api_key_is_sent_in_the_authorization_header(run: Run) -> None:
    http = run.post(decision())
    assert run.main() == 0
    assert http.call_args.kwargs["headers"] == {"Authorization": "Bearer test-key"}


def test_unretryable_decisions_limit_uses_responses_for_remaining_offers(
    run: Run,
) -> None:
    write_records(run.offers, [offer("one"), offer("two")])
    http = run.post(fallback_limit(), response(), response())

    assert run.main("--max-required-years", "5") == 0

    assert len(run.saved_urls()) == 2
    assert [call.args[0].rsplit("/", 1)[-1] for call in http.call_args_list] == [
        "decisions",
        "responses",
        "responses",
    ]
    for call in http.call_args_list[1:]:
        prompt = call.kwargs["json"]["input"][0]["content"]
        assert "more than 5 years" in prompt
        assert "from 0 to 4" in prompt


def test_quota_error_keeps_history_for_next_run(run: Run) -> None:
    write_records(run.offers, [offer("one"), offer("two")])
    http = run.post(error_response(429, "credit_balance_exhausted"))

    assert run.main() == 1

    http.assert_called_once()
    assert not run.history.exists()


def test_quota_error_type_ends_run_without_retry(run: Run) -> None:
    quota = httpx.Response(
        429,
        json={"error": {"type": "insufficient_quota"}},
        request=httpx.Request("POST", "https://api.openai.com/v1/decisions"),
    )
    http = run.post(quota, decision())

    assert run.main() == 1

    http.assert_called_once()


@pytest.mark.parametrize("error_code", ["slow_down", "rate_limit_exceeded"])
def test_temporary_rate_limit_retries_and_saves_result(
    run: Run, clock, error_code: str
) -> None:
    run.monkeypatch.setattr(random, "uniform", lambda _low, _high: 0)
    http = run.post(error_response(429, error_code, "3"), decision())

    assert run.main() == 0

    assert len(run.saved_urls()) == 1
    assert http.call_count == 2
    assert clock.sleeps[0] == 3


def test_waits_grow_without_retry_after(run: Run, clock) -> None:
    run.monkeypatch.setattr(random, "uniform", lambda _low, _high: 0)
    limit = error_response(429, "rate_limit_exceeded")
    run.post(*[limit] * 4, decision())

    assert run.main() == 0

    # Each retry wait is followed by the 2 s request interval.
    assert clock.sleeps == [2, 2, 4, 2, 8, 2, 16, 2]


def test_responses_http_error_ends_run(run: Run) -> None:
    write_records(run.offers, [offer("one"), offer("two")])
    http = run.post(fallback_limit(), error_response(500), response())

    assert run.main() == 1

    assert http.call_count == 2
    assert not run.history.exists()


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
    write_records(run.offers, [offer("one"), offer("two")])
    run.post(*before, body(text), second)

    assert run.main() == 1

    assert run.saved_urls() == [offer("two").url]
    assert "Traceback" not in capsys.readouterr().err
