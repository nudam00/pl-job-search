import json
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

from pl_job_search.cli import main
from tests.integration.justjoin_pages import (
    LISTING,
    OFFER_ONE,
    OFFER_TWO,
    PAGE_TWO,
    html_page,
    listing_page,
    page,
    run_collect,
)

pytestmark = pytest.mark.usefixtures("clock")


def test_collects_pages_and_skips_saved_offer_details(
    site, capsys: pytest.CaptureFixture[str]
) -> None:
    html = {
        LISTING: page(
            {
                "mainEntity": {
                    "@type": "ItemList",
                    "itemListElement": [{"url": OFFER_ONE}],
                }
            },
            '<a aria-label="Next" href="?sortBy=newest&amp;page=2">Next</a>',
        ),
        PAGE_TWO: page(
            {
                "mainEntity": {
                    "@type": "ItemList",
                    "itemListElement": [{"url": OFFER_ONE}, {"url": OFFER_TWO}],
                }
            }
        ),
        OFFER_ONE: page(
            {
                "@type": "JobPosting",
                "title": "AI Engineer",
                "hiringOrganization": {"name": "Example"},
                "description": "Build AI.",
            }
        ),
        OFFER_TWO: page({"@type": "JobPosting", "title": "Data Engineer"}),
    }
    site.pages = {url: html_page(text) for url, text in html.items()}
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        listings = root / "listings.csv"
        listings.write_text(f"url\n{LISTING}\n{LISTING}\n", encoding="utf-8")
        output = root / "offers.jsonl"
        saved_line = (
            json.dumps(
                {
                    "url": OFFER_ONE,
                    "title": "Saved AI Engineer",
                    "company": "Example",
                    "location": None,
                    "date_posted": None,
                    "valid_through": None,
                    "employment_type": None,
                    "description": "Saved description",
                    "salary": None,
                    "source_url": LISTING,
                }
            )
            + "\n"
        )
        output.write_text(saved_line * 2, encoding="utf-8")
        assert main(["collect", str(listings), str(output)]) == 0
        first = capsys.readouterr().err
        assert "new=1" in first
        assert "total=2" in first
        assert main(["collect", str(listings), str(output)]) == 0
        second = capsys.readouterr().err
        assert "new=0" in second
        assert "total=2" in second

        offers = [json.loads(line) for line in output.read_text().splitlines()]
        assert [item["url"] for item in offers] == [OFFER_ONE, OFFER_ONE, OFFER_TWO]
        assert offers[0]["company"] == "Example"
        assert offers[0]["title"] == "Saved AI Engineer"
        assert offers[2]["source_url"] == PAGE_TWO
        fetched = [str(request.url) for request in site.requests]
        assert len(site.requests) == 5
        assert fetched.count(OFFER_ONE) == 0
        assert fetched.count(OFFER_TWO) == 1


def test_rejects_unsupported_host_before_fetching(site) -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        listings = root / "listings.csv"
        listings.write_text(
            f"url\n{LISTING}\nhttps://other.example/jobs\n", encoding="utf-8"
        )
        assert main(["collect", str(listings), str(root / "offers.jsonl")]) == 1
        assert site.requests == []
        assert list(root.glob("*.jsonl")) == []


def test_interrupt_returns_130(
    site, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    site.pages[LISTING] = html_page(listing_page(OFFER_ONE))
    monkeypatch.setattr(time, "sleep", Mock(side_effect=KeyboardInterrupt))
    assert run_collect(tmp_path) == 130
