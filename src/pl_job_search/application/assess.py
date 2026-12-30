"""Application-level use case for assessing offers against a CV using a rubric."""

from collections.abc import Callable
from collections.abc import Set as AbstractSet
from datetime import UTC, datetime

from pl_job_search.domain import Assessment, CandidateProfile, Offer, Rubric

from .ports import InvalidScoreError, MatchScorer, ScorerError


def pending_offers(
    offers: list[Offer],
    assessments: list[Assessment],
    rubric_version: str,
    excluded_urls: AbstractSet[str],
) -> list[Offer]:
    """Return each offer once that is not excluded and has no assessment for the rubric version, regardless of CV."""
    assessed = {a.url for a in assessments if a.rubric_version == rubric_version}
    pending = []
    for offer in offers:
        if offer.url not in assessed and offer.url not in excluded_urls:
            pending.append(offer)
            assessed.add(offer.url)
    return pending


def shortlist_assessments(
    assessments: list[Assessment],
    threshold: float,
    rubric_version: str,
    excluded_urls: AbstractSet[str],
) -> list[Assessment]:
    """Select the latest assessment per URL for the rubric that is not excluded, regardless of CV, best first."""
    current = {
        assessment.url: assessment
        for assessment in assessments
        if assessment.rubric_version == rubric_version
    }
    return sorted(
        (
            assessment
            for assessment in current.values()
            if assessment.score >= threshold and assessment.url not in excluded_urls
        ),
        key=lambda assessment: (-assessment.score, assessment.url),
    )


def assess_pending(
    offers: list[Offer],
    profile: CandidateProfile,
    rubric: Rubric,
    scorer: MatchScorer,
    save: Callable[[Assessment], None],
) -> tuple[int, list[str]]:
    """Score the offers, save each assessment at once and return the completed count and error messages."""
    completed = 0
    errors = []
    for offer in offers:
        try:
            match = scorer.score(profile, offer)
        except ScorerError as exc:
            errors.append(str(exc))
            break
        except InvalidScoreError as exc:
            errors.append(str(exc))
            continue
        save(
            Assessment.for_offer(
                offer, match, profile, rubric.version, datetime.now(UTC).isoformat()
            )
        )
        completed += 1
    return completed, errors
