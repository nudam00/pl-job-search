from dataclasses import replace

import pytest

from pl_job_search.domain import MAX_SCORE, Exclusions, MatchScore, Rubric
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


def test_excluded_urls() -> None:
    title = replace(offer("one"), title="Senior TESTER")
    company = replace(offer("two"), company="Acme Systems")
    without_company = replace(offer("three"), company=None)
    exclusions = Exclusions(
        title_keywords=("tester",),
        company_keywords=("ACME",),
        offer_urls=frozenset({"https://example.com/not-among-offers"}),
    )

    assert exclusions.excluded_urls([title, company, without_company]) == {
        title.url,
        company.url,
        "https://example.com/not-among-offers",
    }


def test_rubric_version_and_instructions() -> None:
    rubric = Rubric(3)

    assert rubric.version == "6:max-required-years=3"
    assert "more than 3 years" in rubric.instructions
