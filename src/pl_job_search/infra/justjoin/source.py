"""Collect offers from Just Join IT listing and detail pages."""

from collections.abc import Iterator
from typing import Any

from pl_job_search.application.ports import OfferSourceError
from pl_job_search.domain import Offer
from pl_job_search.infra.web import SiteClient, check_site_url, reading_site_data

from .offer_parser import parse_listing, parse_offer

HOST = "justjoin.it"


class JustJoinSource:
    """Collects offers from JSON-LD on Just Join IT listing and detail pages."""

    def __init__(self, delay_seconds: float = 0.5) -> None:
        self._client = SiteClient(HOST, "en", delay_seconds)

    def close(self) -> None:
        """Close the HTTP connection pool."""
        self._client.close()

    def collect(self, listing_url: str, known_urls: set[str]) -> Iterator[Offer]:
        """Yield the unknown offers of the listing, following its next page links."""
        listing_path = check_site_url(listing_url, HOST).path
        if not listing_path.startswith("/job-offers/"):
            msg = f"Not a Just Join IT listing URL: {listing_url}"
            raise OfferSourceError(msg)
        seen_pages: set[str] = set()
        seen_offers = set(known_urls)
        page_url: str | None = listing_url
        while page_url:
            if page_url in seen_pages:
                msg = f"Pagination loop at {page_url}"
                raise OfferSourceError(msg)
            seen_pages.add(page_url)
            items, next_url = parse_listing(self._client.get_text(page_url), page_url)
            for item in items:
                with reading_site_data(page_url):
                    url = item["url"]
                    known = url in seen_offers
                if not known:
                    offer = self._offer(url, item, page_url)
                    seen_offers.add(url)
                    yield offer
            if next_url and check_site_url(next_url, HOST).path != listing_path:
                msg = f"Unexpected next page URL: {next_url}"
                raise OfferSourceError(msg)
            page_url = next_url

    def _offer(self, url: str, item: dict[str, Any], source_url: str) -> Offer:
        with reading_site_data(source_url):
            path = check_site_url(url, HOST).path
        if not path.startswith("/job-offer/"):
            msg = f"Unexpected offer URL: {url}"
            raise OfferSourceError(msg)
        return parse_offer(self._client.get_text(url), url, item, source_url)
