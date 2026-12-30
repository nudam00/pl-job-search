"""Collect offers from The Protocol listing and detail pages."""

import operator
from collections.abc import Iterator
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from pl_job_search.application.ports import OfferSourceError
from pl_job_search.domain import Offer
from pl_job_search.infra.web import check_site_url, reading_site_data

from .browser import HOST, ChromeSession
from .offer_parser import parse_listing, parse_offer


class TheProtocolSource:
    """Collect offers from The Protocol using installed Chrome and a temporary browser session."""

    def __init__(self, delay_seconds: float = 5.0) -> None:
        self._browser = ChromeSession(delay_seconds)

    def close(self) -> None:
        """Close the browser."""
        self._browser.close()

    def collect(self, listing_url: str, known_urls: set[str]) -> Iterator[Offer]:
        """Read all listing pages, then yield the unknown offers."""
        seen = set(known_urls)
        for url in self._offer_urls(listing_url):
            if url not in seen:
                offer = self._offer(url, listing_url)
                seen.add(url)
                yield offer

    def _offer_urls(self, listing_url: str) -> list[str]:
        parsed = urlsplit(listing_url)
        query = [
            (key, value)
            for key, value in parse_qsl(parsed.query, keep_blank_values=True)
            if key != "pageNumber"
        ]
        urls: dict[str, str] = {}
        number = 1
        pages = 1
        while number <= pages:
            page_query = query + ([("pageNumber", str(number))] if number > 1 else [])
            url = urlunsplit(parsed._replace(query=urlencode(page_query), fragment=""))
            path = check_site_url(url, HOST).path.rstrip("/")
            if path not in {"/praca", "/filtry"} and not path.startswith("/filtry/"):
                msg = f"Not a The Protocol listing URL: {url}"
                raise OfferSourceError(msg)
            listing = parse_listing(self._browser.read_page(url), url)
            with reading_site_data(url):
                if listing["page"]["number"] != number:
                    msg = f"Unexpected The Protocol page at {url}"
                    raise OfferSourceError(msg)
                if number == 1:
                    pages = operator.index(listing["page"]["count"])
                for posting in listing["offers"]:
                    urls.setdefault(
                        posting["id"],
                        urljoin(url, f"/szczegoly/praca/{posting['offerUrlName']}"),
                    )
            number += 1
        return list(urls.values())

    def _offer(self, url: str, source_url: str) -> Offer:
        path = check_site_url(url, HOST).path
        if (
            not path.startswith(("/szczegoly/praca/", "/praca/"))
            or ",oferta," not in path
        ):
            msg = f"Unexpected The Protocol offer URL: {url}"
            raise OfferSourceError(msg)
        return parse_offer(self._browser.read_page(url), url, source_url)
