"""Fetch pages of one job site."""

from typing import Any

import httpx

from pl_job_search.application.ports import OfferSourceError

from .spacing import RequestSpacing
from .urls import check_site_url

TIMEOUT_SECONDS = 20


def check_status(response: httpx.Response, url: str) -> None:
    """Raise `OfferSourceError` for an error status or a redirect."""
    try:
        response.raise_for_status()
    except httpx.HTTPError as exc:
        msg = f"Cannot fetch {url}: {exc}"
        raise OfferSourceError(msg) from exc


class SiteClient:
    """HTTP client of one host that spaces its requests and follows no redirects."""

    def __init__(self, host: str, language: str, delay_seconds: float) -> None:
        self.host = host
        self.spacing = RequestSpacing(delay_seconds)
        self._client = httpx.Client(
            headers={"User-Agent": "pl-job-search/0.1", "Accept-Language": language},
            timeout=TIMEOUT_SECONDS,
            follow_redirects=False,
        )

    def request(self, method: str, url: str, **options: Any) -> httpx.Response:  # noqa: ANN401
        """Send a request to a URL of the host and return the response with any status."""
        check_site_url(url, self.host)
        self.spacing.wait()
        try:
            return self._client.request(method, url, **options)
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            msg = f"Cannot fetch {url}: {exc}"
            raise OfferSourceError(msg) from exc
        finally:
            self.spacing.mark()

    def get_text(self, url: str) -> str:
        """Return the text of a page, refusing error statuses."""
        response = self.request("GET", url)
        check_status(response, url)
        return response.text

    def close(self) -> None:
        """Close the HTTP connection pool."""
        self._client.close()
