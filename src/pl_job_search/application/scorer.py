"""Fallback scoring across providers."""

import structlog

from pl_job_search.domain import CandidateProfile, MatchScore, Offer

from .ports import MatchScorer, ScorerUnavailableError

log = structlog.get_logger(__name__)


class FallbackMatchScorer:
    """Use a secondary scorer after the primary becomes unavailable."""

    def __init__(self, primary: MatchScorer, fallback: MatchScorer) -> None:
        self.primary = primary
        self.fallback = fallback
        self._using_fallback = False

    def score(self, profile: CandidateProfile, offer: Offer) -> MatchScore:
        """Score with the primary scorer, or with the fallback for the rest of the run."""
        if self._using_fallback:
            return self.fallback.score(profile, offer)
        try:
            return self.primary.score(profile, offer)
        except ScorerUnavailableError as exc:
            self._using_fallback = True
            log.warning("switching_to_fallback_scorer", reason=str(exc))
            return self.fallback.score(profile, offer)
