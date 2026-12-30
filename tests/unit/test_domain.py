from dataclasses import replace

import pytest

from pl_job_search.domain import (
    MAX_SCORE,
    Assessment,
    CandidateProfile,
    Exclusions,
    MatchScore,
    Rubric,
)
from tests.integration.assess_fakes import offer


@pytest.mark.parametrize(("score", "confidence"), [(0, 0), (MAX_SCORE, 1)])
def test_match_score_accepts_its_limits(score: float, confidence: float) -> None:
    assert MatchScore(score, confidence).score == score


@pytest.mark.parametrize(
    ("score", "confidence"),
    [
        (-0.1, 0),
        (4.1, 0),
        (0, -0.1),
        (0, 1.1),
        (float("nan"), 0),
        (0, float("nan")),
    ],
)
def test_match_score_refuses_values_outside_range(
    score: float, confidence: float
) -> None:
    with pytest.raises(ValueError, match="outside expected range"):
        MatchScore(score, confidence)


def test_assessment_for_offer_fills_every_field() -> None:
    scored = replace(
        offer("one"),
        title="Developer",
        company="Acme",
        location="Warsaw",
        date_posted="2025-12-31",
    )

    assessment = Assessment.for_offer(
        scored,
        MatchScore(3, 0.5),
        CandidateProfile(text="CV", cv_hash="hash"),
        Rubric(3),
        "2026-01-01T00:00:00+00:00",
    )

    assert assessment == Assessment(
        url=scored.url,
        title="Developer",
        company="Acme",
        location="Warsaw",
        date_posted="2025-12-31",
        score=3,
        confidence=0.5,
        assessed_at="2026-01-01T00:00:00+00:00",
        cv_hash="hash",
        rubric_version="6:max-required-years=3",
    )


def test_excluded_urls() -> None:
    title = replace(offer("one"), title="Senior TESTER")
    company = replace(offer("two"), company="Acme Systems")
    without_company = replace(offer("three"), company=None)
    assessment = Assessment.for_offer(
        replace(offer("four"), title="Manual tester"),
        MatchScore(1, 1),
        CandidateProfile(text="CV", cv_hash="hash"),
        Rubric(5),
        "2026-01-01T00:00:00+00:00",
    )
    exclusions = Exclusions(
        title_keywords=("tester",),
        company_keywords=("ACME",),
        offer_urls=frozenset({"https://example.com/not-among-offers"}),
    )

    records = [title, company, without_company, assessment]

    assert exclusions.excluded_urls(records) == {
        title.url,
        company.url,
        assessment.url,
        "https://example.com/not-among-offers",
    }


def test_rubric_version_and_instructions() -> None:
    rubric = Rubric(3)

    assert rubric.version == "6:max-required-years=3"
    assert "more than 3 years" in rubric.instructions
