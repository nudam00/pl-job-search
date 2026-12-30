"""Score CVs against job offers using OpenAI responses."""

import json
from typing import Any

from pl_job_search.application.ports import InvalidScoreError, ScorerError
from pl_job_search.domain import (
    LEVELS,
    MAX_SCORE,
    CandidateProfile,
    MatchScore,
    Offer,
    Rubric,
)

from .http_client import REQUEST_TIMEOUT_SECONDS, OpenAIHttpClient, OpenAIHttpError
from .scorer_input import offer_input

MODEL_NAME = "gpt-5.6-luna"


class OpenAIResponsesScorer:
    """Scorer for evaluating CVs against job offers using OpenAI responses."""

    def __init__(self, client: OpenAIHttpClient, rubric: Rubric) -> None:
        self.client = client
        self.rubric = rubric

    def score(self, profile: CandidateProfile, offer: Offer) -> MatchScore:
        """Return the match of the offer."""
        try:
            data = self.client.post(
                "/v1/responses",
                self._payload(profile, offer),
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            content = next(
                item["text"]
                for output in data["output"]
                if output["type"] == "message"
                for item in output["content"]
                if item["type"] == "output_text"
            )
            answer = json.loads(content)
            return MatchScore(float(answer["score"]), float(answer["confidence"]))
        except OpenAIHttpError as exc:
            msg = f"Responses API {exc} for {offer.url}"
            raise ScorerError(msg) from exc
        except (KeyError, StopIteration, TypeError, ValueError) as exc:
            msg = f"Invalid Responses API response for {offer.url}: {exc!r}"
            raise InvalidScoreError(msg) from exc

    def _payload(self, profile: CandidateProfile, offer: Offer) -> dict[str, Any]:
        return {
            "model": MODEL_NAME,
            "reasoning": {"effort": "low"},
            "store": False,
            "input": [
                {
                    "role": "system",
                    "content": self.rubric.instructions
                    + f" Return a score from 0 to {MAX_SCORE} using these levels: "
                    + json.dumps(LEVELS, ensure_ascii=False)
                    + ". A fractional score is allowed. Return confidence from 0 to 1 for how well the available evidence supports the score.",
                },
                {
                    "role": "user",
                    "content": offer_input(profile, offer),
                },
            ],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "offer_match",
                    "strict": True,
                    "schema": {
                        "type": "object",
                        "properties": {
                            "score": {"type": "number"},
                            "confidence": {"type": "number"},
                        },
                        "required": ["score", "confidence"],
                        "additionalProperties": False,
                    },
                }
            },
        }
