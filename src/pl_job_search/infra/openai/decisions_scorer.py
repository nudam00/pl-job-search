"""Score CVs against job offers using OpenAI Decisions API."""

import random
import time
from http import HTTPStatus
from typing import Any

import structlog

from pl_job_search.application.ports import (
    InvalidScoreError,
    ScorerError,
    ScorerUnavailableError,
)
from pl_job_search.domain import LEVELS, CandidateProfile, MatchScore, Offer, Rubric
from pl_job_search.infra.web.spacing import RequestSpacing

from .http_client import REQUEST_TIMEOUT_SECONDS, OpenAIHttpClient, OpenAIHttpError
from .scorer_input import offer_input

RETRY_BUDGET_SECONDS = 180
MAX_ATTEMPTS = 5
MIN_REQUEST_INTERVAL_SECONDS = 2
NON_RETRYABLE_429 = {
    "credit_balance_exhausted",
    "insufficient_quota",
    "organization_spend_limit_exceeded",
    "project_spend_limit_exceeded",
    "organization_usage_limit_exceeded",
}
MODEL_NAME = "gpt-6-luna"
log = structlog.get_logger(__name__)


class OpenAIDecisionsScorer:
    """Scorer for evaluating CVs against job offers using OpenAI Decisions API."""

    def __init__(self, client: OpenAIHttpClient, rubric: Rubric) -> None:
        self.client = client
        self.rubric = rubric
        self._spacing = RequestSpacing(MIN_REQUEST_INTERVAL_SECONDS)

    def score(self, profile: CandidateProfile, offer: Offer) -> MatchScore:
        """Return the match of the offer, retrying temporary errors."""
        try:
            data = self._request(self._payload(profile, offer), offer)
            return self._match(data)
        except (KeyError, StopIteration, TypeError, ValueError) as exc:
            msg = f"Invalid Decisions API response for {offer.url}: {exc!r}"
            raise InvalidScoreError(msg) from exc

    @staticmethod
    def _match(data: dict[str, Any]) -> MatchScore:
        answer = next(a for a in data["answers"] if a["name"] == "match")
        if answer["type"] != "score":
            msg = f"Answer of type {answer['type']}"
            raise ValueError(msg)
        return MatchScore(float(answer["score"]), float(answer["confidence"]))

    def _payload(self, profile: CandidateProfile, offer: Offer) -> dict[str, Any]:
        return {
            "model": MODEL_NAME,
            "input": offer_input(profile, offer),
            "questions": [
                {
                    "type": "score",
                    "name": "match",
                    "instructions": self.rubric.instructions,
                    "levels": LEVELS,
                }
            ],
        }

    def _request(self, payload: dict[str, Any], offer: Offer) -> dict[str, Any]:
        deadline = time.monotonic() + RETRY_BUDGET_SECONDS
        attempt = 0
        while True:
            try:
                return self._send(payload, offer, deadline)
            except OpenAIHttpError as exc:
                detail = f"Decisions API {exc} for {offer.url}"
                delay = self._delay_before_retry(exc, attempt, deadline, detail)
                log.warning(
                    "decision_request_retrying",
                    error=detail,
                    delay_seconds=round(delay, 1),
                )
                time.sleep(delay)
                # The interval also follows the wait for a retry.
                self._spacing.mark()
            attempt += 1

    def _send(
        self, payload: dict[str, Any], offer: Offer, deadline: float
    ) -> dict[str, Any]:
        self._spacing.wait()
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                msg = f"Decisions API retry budget exhausted for {offer.url}"
                raise ScorerError(msg)
            return self.client.post(
                "/v1/decisions",
                payload,
                timeout=min(REQUEST_TIMEOUT_SECONDS, remaining),
            )
        finally:
            self._spacing.mark()

    def _delay_before_retry(
        self, error: OpenAIHttpError, attempt: int, deadline: float, detail: str
    ) -> float:
        # Raising ScorerUnavailableError switches to the fallback, ScorerError stops.
        if (
            error.status
            not in (HTTPStatus.TOO_MANY_REQUESTS, HTTPStatus.SERVICE_UNAVAILABLE)
            or error.code in NON_RETRYABLE_429
            or error.error_type == "insufficient_quota"
        ):
            raise ScorerError(detail) from error
        if attempt == MAX_ATTEMPTS - 1:
            reason = "retries exhausted"
        else:
            delay = self._retry_delay(error, attempt)
            if delay < deadline - time.monotonic():
                return delay
            reason = "Retry-After exceeds retry budget"
        rate_limit = (
            error.status == HTTPStatus.TOO_MANY_REQUESTS
            and error.code == "rate_limit_exceeded"
        )
        failure = ScorerUnavailableError if rate_limit else ScorerError
        msg = f"{detail}; {reason}"
        raise failure(msg) from error

    @staticmethod
    def _retry_delay(error: OpenAIHttpError, attempt: int) -> float:
        jitter = random.uniform(0, 1)  # noqa: S311
        try:
            if error.retry_after is not None:
                return max(0.0, float(error.retry_after)) + jitter
        except ValueError:
            pass
        return float(min(2 ** (attempt + 1), 60)) + jitter
