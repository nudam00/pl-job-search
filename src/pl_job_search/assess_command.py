"""The `assess` command: score job offers against a CV PDF."""

import os
from dataclasses import dataclass
from pathlib import Path

import structlog

from .application import (
    FallbackMatchScorer,
    MatchScorer,
    assess_pending,
    pending_offers,
    shortlist_assessments,
)
from .domain import Assessment, CandidateProfile, Exclusions, Offer, Rubric
from .infra.cv import PdfCvReader
from .infra.openai import (
    OpenAIDecisionsScorer,
    OpenAIHttpClient,
    OpenAIResponsesScorer,
)
from .infra.storage import JsonlStore, read_exclusions, write_shortlist

log = structlog.get_logger(__name__)


@dataclass(frozen=True)
class AssessOptions:
    """Files and settings of one assessment run."""

    offers: Path
    cv: Path
    history: Path
    shortlist: Path
    threshold: float
    exclusions: Path | None
    max_required_years: int


@dataclass(frozen=True)
class _Input:
    offers: list[Offer]
    excluded_urls: set[str]
    profile: CandidateProfile
    history: list[Assessment]


def _create_scorer(rubric: Rubric) -> MatchScorer:
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        msg = "Set OPENAI_API_KEY to assess new offers"
        raise ValueError(msg)
    client = OpenAIHttpClient(key)
    return FallbackMatchScorer(
        OpenAIDecisionsScorer(client, rubric),
        OpenAIResponsesScorer(client, rubric),
    )


def _read_input(options: AssessOptions) -> _Input:
    exclusions = (
        read_exclusions(options.exclusions) if options.exclusions else Exclusions()
    )
    offers = JsonlStore(options.offers, Offer).read()
    profile = PdfCvReader(options.cv).read()
    history = JsonlStore(options.history, Assessment).read(missing_ok=True)
    excluded_urls = exclusions.excluded_urls([*offers, *history])
    return _Input(offers, excluded_urls, profile, history)


def _score_pending(
    pending: list[Offer], data: _Input, rubric: Rubric, history_path: Path
) -> tuple[int, list[str]]:
    store = JsonlStore(history_path, Assessment)

    def save(assessment: Assessment) -> None:
        data.history.append(assessment)
        store.append(assessment)

    return assess_pending(pending, data.profile, rubric, _create_scorer(rubric), save)


def _write_shortlist(options: AssessOptions, data: _Input, rubric: Rubric) -> int:
    selected = shortlist_assessments(
        data.history, options.threshold, rubric.version, data.excluded_urls
    )
    return write_shortlist(options.shortlist, selected)


def assess(options: AssessOptions) -> int:
    """Score the pending offers and write the shortlist; return 1 if the run or any offer failed, 130 if interrupted."""
    rubric = Rubric(options.max_required_years)
    try:
        data = _read_input(options)
        pending = pending_offers(
            data.offers, data.history, rubric.version, data.excluded_urls
        )
        completed, errors = (
            _score_pending(pending, data, rubric, options.history)
            if pending
            else (0, [])
        )
        for error in errors:
            log.error("assessment_failed", error=error)
        selected = _write_shortlist(options, data, rubric)
    except (OSError, ValueError) as exc:
        log.error("assessment_failed", error=str(exc))  # noqa: TRY400
        return 1
    except KeyboardInterrupt:
        log.info("assessment_cancelled")
        return 130
    log.info(
        "assessment_finished",
        assessed=completed,
        shortlisted=selected,
        threshold=options.threshold,
    )
    return 1 if errors else 0
