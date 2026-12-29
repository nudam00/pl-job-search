"""Application-level protocols and errors of offer assessment and collection."""

from collections.abc import Iterable
from typing import Protocol

from pl_job_search.domain import CandidateProfile, MatchScore, Offer


class ScorerError(RuntimeError):
    """The scorer cannot continue, so the run ends."""


class ScorerUnavailableError(ScorerError):
    """The scorer is unavailable for the rest of the run, so the fallback takes over."""


class InvalidScoreError(ValueError):
    """The answer for one offer cannot be used, so the offer is skipped."""


class OfferSourceError(RuntimeError):
    """A source cannot continue, so collection ends."""


class OfferSource(Protocol):
    """Collect offers from a listing."""

    def collect(self, listing_url: str, known_urls: set[str]) -> Iterable[Offer]:
        """Return the offers of the listing whose URLs are not known yet."""
        ...


class MatchScorer(Protocol):
    """Score an offer against a candidate's CV."""

    def score(self, profile: CandidateProfile, offer: Offer) -> MatchScore:
        """Return the match of the offer, raising `InvalidScoreError` or `ScorerError`."""
        ...
