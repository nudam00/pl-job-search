"""Collect offers from No Fluff Jobs listing and detail pages."""

import json
import time
from collections.abc import Iterator
from datetime import UTC
from email.utils import parsedate_to_datetime
from http import HTTPStatus
from typing import Any
from urllib.parse import parse_qsl, urljoin, urlparse

import httpx
import structlog

from pl_job_search.application.ports import OfferSourceError
from pl_job_search.domain import Offer
from pl_job_search.infra.web import (
    SiteClient,
    check_site_url,
    check_status,
    reading_site_data,
)

from .offer_parser import parse_listing, parse_offer

log = structlog.get_logger(__name__)
HOST = "nofluffjobs.com"
SEARCH_URL = "https://nofluffjobs.com/api/search/posting"
MAX_RATE_LIMIT_RETRIES = 5
MAX_RETRY_WAIT_SECONDS = 300
MAX_REQUEST_DELAY_SECONDS = 30


class NoFluffSource:
    """Collects offers from No Fluff Jobs listing and detail pages."""

    def __init__(self, delay_seconds: float = 2.0) -> None:
        self._client = SiteClient(HOST, "pl", delay_seconds)

    def close(self) -> None:
        """Close the HTTP connection pool."""
        self._client.close()

    def collect(self, listing_url: str, known_urls: set[str]) -> Iterator[Offer]:
        """Yield the unknown offers of the listing."""
        seen_offers = set(known_urls)
        for posting in self._all_postings(listing_url):
            with reading_site_data(listing_url):
                slug = posting.get("url") or posting["location"]["places"][0]["url"]
                url = urljoin(listing_url, f"/pl/job/{slug}")
            if url not in seen_offers:
                offer = self._offer(url, listing_url)
                seen_offers.add(url)
                yield offer

    def _all_postings(self, listing_url: str) -> list[dict[str, Any]]:
        path = check_site_url(listing_url, HOST).path
        if not path.startswith("/pl/") or path.startswith("/pl/job/"):
            msg = f"Not a No Fluff Jobs listing URL: {listing_url}"
            raise OfferSourceError(msg)
        html = self._request_with_retries("GET", listing_url).text
        listing = parse_listing(html, listing_url)
        with reading_site_data(listing_url):
            use_api = listing["exactMatchesPages"] > 1
            if use_api:
                listing = self._search(listing, listing_url)
            postings = self._postings(listing, use_api=use_api)
            expected = listing.get("divs")
            if expected is not None and len(postings) != expected:
                msg = (
                    f"Incomplete No Fluff Jobs listing: found {len(postings)} "
                    f"unique offers, expected {expected} at {listing_url}"
                )
                raise OfferSourceError(msg)
        return postings

    def _search(self, listing: dict[str, Any], listing_url: str) -> dict[str, Any]:
        sort = dict(parse_qsl(urlparse(listing_url).query)).get("sort")
        response = self._request_with_retries(
            "POST",
            SEARCH_URL,
            params={
                "page": 1,
                "limit": listing["divs"],
                "salaryCurrency": "original",
                "salaryPeriod": "original",
                "region": "pl",
                "withSalaryMatch": "true",
                **({"sort": sort} if sort else {}),
            },
            headers={"Content-Type": "application/postingSearch+json"},
            json={
                "rawSearch": listing.get("rawSearch", ""),
                "criteriaSearch": listing.get("criteriaSearch", {}),
            },
        )
        return json.loads(response.text)

    def _postings(
        self, listing: dict[str, Any], *, use_api: bool
    ) -> list[dict[str, Any]]:
        postings: list[dict[str, Any]] = listing["postings"]
        if not use_api:
            return postings if listing["exactMatchesPages"] else []
        unique: dict[str, dict[str, Any]] = {}
        for posting in postings:
            unique.setdefault(posting.get("reference") or posting["id"], posting)
        return list(unique.values())

    def _offer(self, url: str, source_url: str) -> Offer:
        path = check_site_url(url, HOST).path
        if not path.startswith("/pl/job/"):
            msg = f"Unexpected offer URL: {url}"
            raise OfferSourceError(msg)
        html = self._request_with_retries("GET", url).text
        return parse_offer(html, url, source_url)

    def _request_with_retries(
        self,
        method: str,
        url: str,
        **options: Any,  # noqa: ANN401
    ) -> httpx.Response:
        attempt = 0
        while True:
            response = self._client.request(method, url, **options)
            if response.status_code != HTTPStatus.TOO_MANY_REQUESTS:
                check_status(response, url)
                return response
            if attempt == MAX_RATE_LIMIT_RETRIES:
                msg = f"Cannot fetch {url}: rate limited after {attempt} retries"
                raise OfferSourceError(msg)
            wait = self._retry_delay(response, attempt)
            if wait > MAX_RETRY_WAIT_SECONDS:
                msg = f"Cannot fetch {url}: rate limited for {wait} seconds"
                raise OfferSourceError(msg)
            log.warning(
                "offer_source_rate_limited",
                url=url,
                retry_in_seconds=wait,
                retry=attempt + 1,
                max_retries=MAX_RATE_LIMIT_RETRIES,
                request_delay_seconds=self._client.spacing.delay_seconds,
            )
            time.sleep(wait)
            # A full request delay still follows the wait.
            self._client.spacing.mark()
            attempt += 1

    def _retry_delay(self, response: httpx.Response, attempt: int) -> float:
        # Also slows down all later requests of this source.
        spacing = self._client.spacing
        if spacing.delay_seconds < MAX_REQUEST_DELAY_SECONDS:
            spacing.delay_seconds = min(
                MAX_REQUEST_DELAY_SECONDS, max(5, spacing.delay_seconds * 2)
            )
        retry_after = response.headers.get("Retry-After", "").strip()
        if retry_after.isdecimal():
            return float(retry_after)
        if retry_after:
            try:
                deadline = parsedate_to_datetime(retry_after)
                if deadline.tzinfo is None:
                    deadline = deadline.replace(tzinfo=UTC)
                return max(0, deadline.timestamp() - time.time())
            except (ValueError, TypeError, OverflowError):
                pass
        return min(MAX_RETRY_WAIT_SECONDS, 30 * 2.0**attempt)
