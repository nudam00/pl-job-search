"""Application-level use case for collecting offers from various sources."""

from collections.abc import Callable, Iterable, Mapping
from urllib.parse import urlparse

from pl_job_search.domain import Offer

from .ports import OfferSource, OfferSourceError


def collect_offers(
    urls: Iterable[str],
    sources: Mapping[str, OfferSource],
    existing: Iterable[Offer] = (),
    save: Callable[[Offer], None] | None = None,
) -> list[Offer]:
    """Return the saved and newly collected offers, using the source registered for each URL's hostname."""
    offers = {offer.url: offer for offer in existing}
    for url in urls:
        source = sources.get(urlparse(url).hostname or "")
        if source is None:
            msg = f"No offer source for {url}"
            raise OfferSourceError(msg)
        for offer in source.collect(url, set(offers)):
            if offer.url not in offers:
                if save is not None:
                    save(offer)
                offers[offer.url] = offer
    return list(offers.values())
