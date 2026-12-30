"""Interact with the OpenAI API using HTTP requests."""

from typing import Any

import httpx

from pl_job_search.application.ports import InvalidScoreError, ScorerError

REQUEST_TIMEOUT_SECONDS = 120


class OpenAIHttpError(ScorerError):
    """The OpenAI API answered with an error status."""

    def __init__(
        self,
        status: int,
        code: str,
        error_type: str | None,
        message: str,
        retry_after: str | None,
    ) -> None:
        self.status = status
        self.code = code
        self.error_type = error_type
        self.retry_after = retry_after
        super().__init__(
            f"HTTP {status} ({code})" + (f": {message[:200]}" if message else "")
        )


class OpenAIHttpClient:
    """HTTP client for interacting with the OpenAI API."""

    def __init__(self, api_key: str) -> None:
        # httpx would fail on each request with an error that shows the key.
        if not (api_key.isascii() and api_key.isprintable()) or " " in api_key:
            msg = "OPENAI_API_KEY must be ASCII without spaces or control characters"
            raise ValueError(msg)
        self.api_key = api_key

    def post(
        self, path: str, payload: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        """Send a POST request with a timeout in seconds and return the JSON object of the answer."""
        try:
            response = httpx.post(
                f"https://api.openai.com{path}",
                json=payload,
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=timeout,
                follow_redirects=False,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            try:
                body = exc.response.json()
            except (ValueError, TypeError):
                body = {}
            error = body.get("error") if isinstance(body, dict) else None
            if not isinstance(error, dict):
                error = {}
            raise OpenAIHttpError(
                exc.response.status_code,
                error.get("code") or "unknown",
                error.get("type"),
                str(error.get("message") or ""),
                exc.response.headers.get("Retry-After"),
            ) from exc
        except httpx.RequestError as exc:
            msg = f"OpenAI request failed: {exc}"
            raise ScorerError(msg) from exc
        msg = "Invalid OpenAI JSON response"
        try:
            data = response.json()
        except ValueError as exc:
            raise InvalidScoreError(msg) from exc
        if not isinstance(data, dict):
            raise InvalidScoreError(msg)
        return data
