"""The `assess` command: score job offers against a CV PDF."""

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict, cast

import structlog

from .application import (
    RUBRIC_VERSION,
    FallbackMatchScorer,
    MatchScorer,
    assess_pending,
    pending_offers,
    shortlist_assessments,
)
from .domain import Assessment, Offer
from .infra.cv import PdfCvReader
from .infra.openai import (
    OpenAIDecisionsScorer,
    OpenAIHttpClient,
    OpenAIResponsesScorer,
)
from .infra.storage import CsvStore, JsonlStore

log = structlog.get_logger(__name__)


class Exclusions(TypedDict):
    """Structure of the exclusions JSON file."""

    exclude_title_keywords: list[str]
    exclude_offer_urls: list[str]
    exclude_company_keywords: list[str]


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


def _create_scorer(max_required_years: int | None) -> MatchScorer:
    client = OpenAIHttpClient(os.environ["OPENAI_API_KEY"])
    return FallbackMatchScorer(
        OpenAIDecisionsScorer(client, max_required_years),
        OpenAIResponsesScorer(client, max_required_years),
    )


def _read_exclusions(path: Path) -> Exclusions:
    exclusions = json.loads(path.read_text(encoding="utf-8"))
    required = {
        "exclude_title_keywords",
        "exclude_offer_urls",
        "exclude_company_keywords",
    }
    if (
        not isinstance(exclusions, dict)
        or set(exclusions) != required
        or any(
            not isinstance(exclusions[key], list)
            or any(
                not isinstance(item, str) or not item.strip()
                for item in exclusions[key]
            )
            for key in exclusions
        )
    ):
        msg = "Exclusions must contain exclude_title_keywords, exclude_offer_urls, and exclude_company_keywords lists of nonempty strings"
        raise ValueError(msg)
    return cast("Exclusions", exclusions)


def assess(options: AssessOptions) -> int:
    """Assess job offers against a CV PDF and save the results to a JSONL file.

    Args:
        options (AssessOptions): The files and settings of the run.

    Returns:
        int: 0 on success, 1 if the run or the scoring of any offer failed.

    """
    rubric_version = f"{RUBRIC_VERSION}:max-required-years={options.max_required_years}"
    try:
        exclusions: Exclusions = (
            _read_exclusions(options.exclusions)
            if options.exclusions
            else {
                "exclude_title_keywords": [],
                "exclude_offer_urls": [],
                "exclude_company_keywords": [],
            }
        )
        offers = JsonlStore(options.offers, Offer).read()
        excluded_urls = set(exclusions["exclude_offer_urls"]) | {
            offer.url
            for offer in offers
            if any(
                keyword.casefold() in offer.title.casefold()
                for keyword in exclusions["exclude_title_keywords"]
            )
            or any(
                keyword.casefold() in (offer.company or "").casefold()
                for keyword in exclusions["exclude_company_keywords"]
            )
        }
        cv_hash, cv_text = PdfCvReader(options.cv).read()
        history_store = JsonlStore(options.history, Assessment)
        history = history_store.read(missing_ok=True)
        pending = pending_offers(
            [offer for offer in offers if offer.url not in excluded_urls],
            history,
            rubric_version,
        )
        if pending and not os.environ.get("OPENAI_API_KEY"):
            log.error(
                "assessment_failed", error="Set OPENAI_API_KEY to assess new offers"
            )
            return 1
        completed, errors = (
            assess_pending(
                pending,
                cv_text,
                cv_hash,
                history,
                _create_scorer(options.max_required_years),
                history_store.write,
                rubric_version,
            )
            if pending
            else (0, [])
        )
        for error in errors:
            log.error("assessment_failed", error=error)
        selected = CsvStore.write_shortlist(
            options.shortlist,
            [
                assessment
                for assessment in shortlist_assessments(
                    history, options.threshold, rubric_version
                )
                if assessment.url not in excluded_urls
            ],
        )
    except (OSError, ValueError) as exc:
        log.error("assessment_failed", error=str(exc))  # noqa: TRY400
        return 1
    log.info(
        "assessment_finished",
        assessed=completed,
        shortlisted=selected,
        threshold=options.threshold,
    )
    return 1 if errors else 0
