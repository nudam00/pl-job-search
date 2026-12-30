"""Domain model for offer assessments."""

from dataclasses import dataclass

from .candidate_profile import CandidateProfile
from .offer import Offer
from .rubric import MAX_SCORE, Rubric


@dataclass(frozen=True)
class MatchScore:
    """A score from 0 to the top rubric level with a confidence from 0 to 1."""

    score: float
    confidence: float

    def __post_init__(self) -> None:
        """Refuse values outside their ranges, also NaN."""
        if not (0 <= self.score <= MAX_SCORE and 0 <= self.confidence <= 1):
            msg = "Score or confidence outside expected range"
            raise ValueError(msg)


@dataclass(frozen=True)
class Assessment:
    """The result of one match assessment of an offer.

    `assessed_at` is UTC in ISO 8601. `cv_hash` is metadata only and does not decide whether the assessment is reused.
    """

    url: str
    title: str
    company: str | None
    location: str | None
    date_posted: str | None
    score: float
    confidence: float
    assessed_at: str
    cv_hash: str
    rubric_version: str

    @classmethod
    def for_offer(
        cls,
        offer: Offer,
        match: MatchScore,
        profile: CandidateProfile,
        rubric: Rubric,
        assessed_at: str,
    ) -> "Assessment":
        """Create the record of one scored offer."""
        return cls(
            url=offer.url,
            title=offer.title,
            company=offer.company,
            location=offer.location,
            date_posted=offer.date_posted,
            score=match.score,
            confidence=match.confidence,
            assessed_at=assessed_at,
            cv_hash=profile.cv_hash,
            rubric_version=rubric.version,
        )
