from dataclasses import replace

from pl_job_search.application import pending_offers, shortlist_assessments
from pl_job_search.domain import Assessment
from tests.integration.assess_fakes import offer


def assessment(url: str, score: float, rubric_version: str = "now") -> Assessment:
    """Return an assessment of the URL."""
    return Assessment(url, "t", None, None, None, score, 1, "a", "h", rubric_version)


def shortlisted(*assessments: Assessment) -> list[tuple[str, float]]:
    """Return the URL and score of each offer shortlisted from 2 points up."""
    selected = shortlist_assessments(list(assessments), 2, "now", set())
    return [(a.url, a.score) for a in selected]


def test_shortlist_is_best_first() -> None:
    result = shortlisted(assessment("a", 2.5), assessment("b", 3.5))
    assert result == [("b", 3.5), ("a", 2.5)]


def test_score_equal_to_threshold_is_shortlisted() -> None:
    result = shortlisted(assessment("a", 2), assessment("b", 1.9))
    assert result == [("a", 2)]


def test_latest_assessment_of_url_counts() -> None:
    result = shortlisted(
        assessment("a", 4),
        assessment("a", 1),
        assessment("b", 1),
        assessment("b", 3),
    )
    assert result == [("b", 3)]


def test_other_rubric_versions_are_left_out() -> None:
    result = shortlisted(
        assessment("a", 3), replace(assessment("a", 4), rubric_version="old")
    )
    assert result == [("a", 3)]


def test_repeated_offer_is_pending_once() -> None:
    one = offer("one")
    assert pending_offers([one, one], [], "now", set()) == [one]
