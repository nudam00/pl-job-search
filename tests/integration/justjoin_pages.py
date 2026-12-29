"""Just Join IT pages and a collect run, shared by the integration tests."""

import json
from pathlib import Path

import httpx
import pytest

from src.collect_cli import main

LISTING = "https://justjoin.it/job-offers/all-locations/ai?sortBy=newest"
PAGE_TWO = LISTING + "&page=2"
OFFER_ONE = "https://justjoin.it/job-offer/one"
OFFER_TWO = "https://justjoin.it/job-offer/two"


def page(document: dict[str, object], next_link: str = "") -> str:
    """Return HTML with the document as JSON-LD."""
    return (
        '<html><script type="application/ld+json">'
        + json.dumps(document)
        + "</script>"
        + next_link
        + "</html>"
    )


def html_page(text: str) -> httpx.Response:
    """Return a successful response with the HTML."""
    return httpx.Response(200, text=text)


def listing_page(*urls: str, next_link: str = "") -> str:
    """Return a listing page with the offer URLs."""
    items = [{"url": url} for url in urls]
    return page(
        {"mainEntity": {"@type": "ItemList", "itemListElement": items}}, next_link
    )


def next_link(href: str) -> str:
    """Return the link to the next listing page."""
    return f'<a aria-label="Next" href="{href}">Next</a>'


def run_collect(
    monkeypatch: pytest.MonkeyPatch, root: Path, listing: str = LISTING
) -> int:
    """Run the `collect` command on one listing."""
    listings = root / "listings.csv"
    listings.write_text(f"url\n{listing}\n", encoding="utf-8")
    argv = ["collect", str(listings), str(root / "offers.jsonl")]
    monkeypatch.setattr("sys.argv", argv)
    return main()
