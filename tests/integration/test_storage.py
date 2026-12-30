import csv
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import pytest

from pl_job_search.cli import main
from pl_job_search.domain import Assessment, Exclusions, Offer
from pl_job_search.infra.storage import (
    JsonlStore,
    read_exclusions,
    read_listings,
    write_shortlist,
)
from tests.integration.assess_fakes import offer


@dataclass(frozen=True)
class Record:
    """A minimal record to store."""

    name: str


def test_append_after_missing_final_newline_keeps_both_records(tmp_path: Path) -> None:
    path = tmp_path / "records.jsonl"
    path.write_text('{"name": "one"}', encoding="utf-8")
    store = JsonlStore(path, Record)
    store.append(Record("two"))
    assert store.read() == [Record("one"), Record("two")]


def test_missing_file_is_empty_when_allowed(tmp_path: Path) -> None:
    assert JsonlStore(tmp_path / "none.jsonl", Record).read(missing_ok=True) == []


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        ("name\nexample\n", "CSV must have a 'url' column"),
        ("url\n\n  \n", "CSV contains no listing URLs"),
    ],
)
def test_invalid_listings_csv_fails(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    contents: str,
    message: str,
) -> None:
    listings = tmp_path / "listings.csv"
    listings.write_text(contents, encoding="utf-8")
    output = tmp_path / "offers.jsonl"

    assert main(["collect", str(listings), str(output)]) == 1

    assert message in capsys.readouterr().err
    assert not output.exists()


def test_listings_csv_with_bom_is_read(tmp_path: Path) -> None:
    path = tmp_path / "listings.csv"
    path.write_text("url\nhttps://example.com\n", encoding="utf-8-sig")
    assert read_listings(path) == ["https://example.com"]


def test_exclusions_lists_may_be_empty(tmp_path: Path) -> None:
    path = tmp_path / "exclusions.json"
    path.write_text(
        '{"exclude_title_keywords": [], "exclude_offer_urls": [], "exclude_company_keywords": []}',
        encoding="utf-8",
    )
    assert read_exclusions(path) == Exclusions()


NOT_THE_LISTS = "Exclusions must contain"


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        ("{", "Expecting"),
        ("[]", NOT_THE_LISTS),
        (
            '{"exclude_title_keywords": [], "exclude_offer_urls": []}',
            NOT_THE_LISTS,
        ),
        (
            '{"exclude_title_keywords": ["  "], "exclude_offer_urls": [], "exclude_company_keywords": []}',
            NOT_THE_LISTS,
        ),
        (
            '{"exclude_title_keywords": [], "exclude_offer_urls": [42], "exclude_company_keywords": []}',
            NOT_THE_LISTS,
        ),
        (
            '{"exclude_title_keywords": [], "exclude_offer_urls": [], "exclude_company_keywords": "acme"}',
            NOT_THE_LISTS,
        ),
    ],
)
def test_invalid_exclusions_name_the_file(
    tmp_path: Path, contents: str, message: str
) -> None:
    path = tmp_path / "exclusions.json"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError, match=rf"exclusions\.json: {message}"):
        read_exclusions(path)


@pytest.mark.parametrize("title", ["=1+1", "+1", "-1", "@cmd", "\ttab", "\rreturn"])
def test_shortlist_neutralizes_formulas(tmp_path: Path, title: str) -> None:
    path = tmp_path / "shortlist.csv"
    assessment = Assessment(
        "https://example.com", title, "C++ (=senior)", None, None, -1.5, 1, "", "", ""
    )

    write_shortlist(path, [assessment])

    with path.open(newline="", encoding="utf-8") as file:
        [row] = csv.DictReader(file)
    assert row["title"] == f"'{title}"
    assert row["company"] == "C++ (=senior)"
    assert row["score"] == "-1.5"


def test_unicode_line_separators_survive(tmp_path: Path) -> None:
    text = "a\u2028b\u2029c\x85d"
    first = replace(offer("one"), description=text)
    second = replace(offer("two"), description=text)
    store = JsonlStore(tmp_path / "offers.jsonl", Offer)

    store.append(first)
    store.append(second)

    assert store.read() == [first, second]


def broken(record: Offer | Assessment, **changes: object) -> str:
    """Return the record as JSON with the changed fields."""
    return json.dumps(asdict(record) | changes)


OFFER = offer("one")
ASSESSMENT = Assessment("u", "t", None, None, None, 3, 1, "a", "h", "r")


@pytest.mark.parametrize(
    ("record", "line"),
    [
        (OFFER, '{"url": "https://example.com"}'),
        (OFFER, broken(OFFER, unknown=1)),
        (OFFER, "[]"),
        (OFFER, broken(OFFER, title=None)),
        (OFFER, '{"url": "https'),
        (ASSESSMENT, broken(ASSESSMENT, score="3")),
    ],
)
def test_broken_record_names_file_and_line(
    tmp_path: Path, record: Offer | Assessment, line: str
) -> None:
    path = tmp_path / "offers.jsonl"
    path.write_text(f"{broken(record)}\n{line}\n", encoding="utf-8")

    with pytest.raises(ValueError, match=r"offers\.jsonl, line 2: "):
        JsonlStore(path, type(record)).read()


def test_file_that_is_not_utf8_is_named(tmp_path: Path) -> None:
    path = tmp_path / "offers.jsonl"
    path.write_bytes(b"\xff\n")
    with pytest.raises(ValueError, match=r"offers\.jsonl"):
        JsonlStore(path, Offer).read()
