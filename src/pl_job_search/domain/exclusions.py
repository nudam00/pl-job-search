"""The candidate's criteria that keep offers out."""

from collections.abc import Iterable
from dataclasses import dataclass

from .offer import Offer


@dataclass(frozen=True)
class Exclusions:
    """Keywords and offer URLs that keep offers out of assessment and the shortlist."""

    title_keywords: tuple[str, ...] = ()
    company_keywords: tuple[str, ...] = ()
    offer_urls: frozenset[str] = frozenset()

    def excluded_urls(self, offers: Iterable[Offer]) -> set[str]:
        """Return the listed URLs and those of offers whose title or company has a keyword, ignoring case."""
        return set(self.offer_urls) | {
            offer.url
            for offer in offers
            if self._contains(offer.title, self.title_keywords)
            or self._contains(offer.company or "", self.company_keywords)
        }

    @staticmethod
    def _contains(text: str, keywords: tuple[str, ...]) -> bool:
        return any(keyword.casefold() in text.casefold() for keyword in keywords)
