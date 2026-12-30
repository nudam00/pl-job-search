import json
import time
from contextlib import closing
from email.utils import formatdate
from pathlib import Path

import httpx
import pytest

from pl_job_search.application.ports import OfferSourceError
from pl_job_search.domain import Offer
from pl_job_search.infra.nofluff import NoFluffSource
from tests.integration.justjoin_pages import run_collect

pytestmark = pytest.mark.usefixtures("clock")

LISTING = "https://nofluffjobs.com/pl/python"
API = "https://nofluffjobs.com/api/search/posting"
SLUG = "python-dev-example"
OFFER = f"https://nofluffjobs.com/pl/job/{SLUG}"
SALARY = {"types": {"b2b": {}, "permanent": {}}, "currency": "PLN"}
POSTING = {
    "title": "Python Developer",
    "company": {"name": "Example"},
    "location": {"places": [{"city": "Warszawa"}, {"city": "Remote"}]},
    "posted": 1_700_000_000_000,
    "expiresAt": "2023-12-14",
    "essentials": {"originalSalary": SALARY},
    "requirements": {
        "description": "<p>Build <b>APIs</b></p>",
        "musts": [{"value": "Python"}, {"value": "SQL"}],
        "nices": [{"value": "Go"}],
    },
    "details": {"description": "<ul><li>Review code</li></ul>"},
}


def state_page(state: dict[str, object]) -> httpx.Response:
    """Return a page with the server state of No Fluff Jobs."""
    script = json.dumps(state)
    return httpx.Response(
        200,
        text=f'<script id="serverApp-state" type="application/json">{script}</script>',
    )


def listing_page(
    postings: list[dict[str, object]], pages: int = 1, divs: int | None = None
) -> httpx.Response:
    """Return a listing page with the postings."""
    listing = {
        "exactMatchesPages": pages,
        "divs": len(postings) if divs is None else divs,
        "postings": postings,
        "rawSearch": "python",
        "criteriaSearch": {"category": ["backend"]},
    }
    return state_page({"listing": listing})


def offer_page(posting: dict[str, object] = POSTING) -> httpx.Response:
    """Return the page of one posting."""
    return state_page({f"/posting/{SLUG}": posting})


def empty_listing() -> httpx.Response:
    """Return a listing without matches, only with a suggestion."""
    return listing_page([{"id": "suggestion", "url": SLUG}], pages=0, divs=0)


def collect(url: str = LISTING, known_urls: set[str] | None = None) -> list[Offer]:
    """Collect the unknown offers of a No Fluff Jobs listing."""
    with closing(NoFluffSource()) as source:
        return list(source.collect(url, known_urls or set()))


def test_maps_posting_to_offer(site) -> None:
    site.pages = {
        LISTING: listing_page([{"id": "a", "url": SLUG}]),
        OFFER: offer_page(),
    }

    assert collect() == [
        Offer(
            url=OFFER,
            title="Python Developer",
            company="Example",
            location="Warszawa",
            date_posted="2023-11-14",
            valid_through="2023-12-14",
            employment_type="b2b, permanent",
            description="Build APIs\nReview code\nRequired: Python, SQL\nPreferred: Go",
            salary=SALARY,
            source_url=LISTING,
        )
    ]


def test_missing_optional_data_gives_none(site) -> None:
    posting = dict.fromkeys(
        ("company", "location", "essentials", "details", "posted"), None
    )
    site.pages = {
        LISTING: listing_page([{"id": "a", "url": SLUG}]),
        OFFER: offer_page(posting),
    }

    [offer] = collect()

    assert offer.company is None
    assert offer.location is None
    assert offer.date_posted is None
    assert offer.salary is None
    assert offer.employment_type == ""


def test_multi_page_listing_uses_search_api(site) -> None:
    url = f"{LISTING}?sort=newest"
    postings = [
        {"id": "a", "reference": "R1", "url": SLUG},
        {"id": "b", "reference": "R1", "url": f"{SLUG}-copy"},
        {"id": "c", "reference": "R2", "url": "go-dev-example"},
    ]
    other = "https://nofluffjobs.com/pl/job/go-dev-example"
    site.pages = {
        url: listing_page(postings[:1], pages=2, divs=2),
        API: httpx.Response(200, json={"exactMatchesPages": 2, "postings": postings}),
        OFFER: offer_page(),
        other: offer_page(),
    }

    assert [offer.url for offer in collect(url)] == [OFFER, other]

    search = site.requests[1]
    assert search.method == "POST"
    assert dict(search.url.params) == {
        "page": "1",
        "limit": "2",
        "salaryCurrency": "original",
        "salaryPeriod": "original",
        "region": "pl",
        "withSalaryMatch": "true",
        "sort": "newest",
    }
    assert search.headers["Content-Type"] == "application/postingSearch+json"
    assert json.loads(search.content) == {
        "rawSearch": "python",
        "criteriaSearch": {"category": ["backend"]},
    }


def test_listing_without_matches_gives_no_offers(site) -> None:
    site.pages[LISTING] = empty_listing()
    assert collect() == []


def test_posting_without_url_uses_first_place(site) -> None:
    posting = {"id": "a", "location": {"places": [{"url": SLUG}]}}
    site.pages = {LISTING: listing_page([posting]), OFFER: offer_page()}
    assert [offer.url for offer in collect()] == [OFFER]


def test_incomplete_listing_fails(site) -> None:
    site.pages[LISTING] = listing_page([{"id": "a", "url": SLUG}], divs=2)
    with pytest.raises(OfferSourceError, match="Incomplete No Fluff Jobs listing"):
        collect()


def test_known_offer_is_not_fetched(site) -> None:
    site.pages[LISTING] = listing_page([{"id": "a", "url": SLUG}])
    assert collect(known_urls={OFFER}) == []
    assert len(site.requests) == 1


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("http://nofluffjobs.com/pl/python", "Unexpected nofluffjobs.com URL"),
        ("https://other.example/pl/python", "Unexpected nofluffjobs.com URL"),
        ("https://nofluffjobs.com/pl/job/x", "Not a No Fluff Jobs"),
        ("https://nofluffjobs.com/en/python", "Not a No Fluff Jobs"),
    ],
)
def test_rejects_other_urls(site, url: str, message: str) -> None:
    with pytest.raises(OfferSourceError, match=message):
        collect(url)
    assert site.requests == []


@pytest.mark.parametrize(
    ("broken", "message"),
    [(LISTING, "No listing data found"), (OFFER, "No posting data found")],
)
def test_missing_state_fails(site, broken: str, message: str) -> None:
    site.pages = {
        LISTING: listing_page([{"id": "a", "url": SLUG}]),
        OFFER: offer_page(),
    }
    site.pages[broken] = httpx.Response(200, text="<html></html>")
    with pytest.raises(OfferSourceError, match=message):
        collect()


def rate_limited(retry_after: str | None) -> httpx.Response:
    """Return a 429 response, with `Retry-After` when given."""
    headers = {} if retry_after is None else {"Retry-After": retry_after}
    return httpx.Response(429, headers=headers)


def test_rate_limit_waits_and_slows_down(site, clock) -> None:
    site.pages[LISTING] = [rate_limited("3"), empty_listing()]
    assert collect() == []
    assert clock.sleeps == pytest.approx([3, 5])


@pytest.mark.parametrize(
    ("retry_after", "wait"),
    [
        (None, 30),
        ("nonsense", 30),
        (formatdate(1_700_000_060, usegmt=True), 60),
    ],
)
def test_rate_limit_delay(
    site, clock, monkeypatch: pytest.MonkeyPatch, retry_after: str | None, wait: int
) -> None:
    monkeypatch.setattr(time, "time", lambda: 1_700_000_000.0)
    site.pages[LISTING] = [rate_limited(retry_after), empty_listing()]
    collect()
    assert clock.sleeps[0] == pytest.approx(wait)


@pytest.mark.parametrize(
    ("responses", "message"),
    [
        ([rate_limited("1")] * 6, "rate limited after 5 retries"),
        ([rate_limited("301")], "rate limited for 301"),
    ],
)
def test_rate_limit_gives_up(
    site, responses: list[httpx.Response], message: str
) -> None:
    site.pages[LISTING] = list(responses)
    with pytest.raises(OfferSourceError, match=message):
        collect()
    assert len(site.requests) == len(responses)


def test_http_error_fails(site) -> None:
    site.pages[LISTING] = httpx.Response(500)
    with pytest.raises(OfferSourceError, match="Cannot fetch"):
        collect()


@pytest.mark.parametrize(
    "origin",
    [
        "https://nofluffjobs.com:8443",
        "https://user:pw@nofluffjobs.com",
        "https://nofluffjobs.com:bad",
    ],
)
def test_rejects_foreign_port_and_credentials(site, origin: str) -> None:
    with pytest.raises(OfferSourceError, match="URL"):
        collect(f"{origin}/pl/python")
    assert site.requests == []


@pytest.mark.parametrize(
    ("listing", "offer"),
    [
        (listing_page([{}]), None),
        (httpx.Response(200, text='<script id="serverApp-state">{x</script>'), None),
        (
            listing_page([{"id": "a", "url": SLUG}]),
            offer_page({"requirements": {"musts": [{}]}}),
        ),
    ],
)
def test_changed_site_data_is_reported(
    site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    listing: httpx.Response,
    offer: httpx.Response | None,
) -> None:
    site.pages = {LISTING: listing}
    if offer is not None:
        site.pages[OFFER] = offer

    assert run_collect(tmp_path, LISTING) == 1

    assert "the site may have changed" in capsys.readouterr().err


@pytest.mark.parametrize("posted", [1_767_000_000_000_000, 10**20])
def test_date_out_of_range_is_reported(site, posted: int) -> None:
    site.pages = {
        LISTING: listing_page([{"id": "a", "url": SLUG}]),
        OFFER: offer_page(POSTING | {"posted": posted}),
    }

    with pytest.raises(OfferSourceError, match="the site may have changed"):
        collect()


def test_text_after_last_tag_is_kept(site) -> None:
    posting = POSTING | {"requirements": {"nices": [{"value": "R&D"}]}, "details": {}}
    site.pages = {
        LISTING: listing_page([{"id": "a", "url": SLUG}]),
        OFFER: offer_page(posting),
    }

    [offer] = collect()

    assert offer.description == "Required:\nPreferred: R&D"


@pytest.mark.parametrize(
    "changes",
    [
        {"essentials": {"originalSalary": None}},
        {"requirements": {"musts": None}},
        {"requirements": {"nices": None}},
    ],
)
def test_null_optional_data_is_accepted(site, changes: dict[str, object]) -> None:
    site.pages = {
        LISTING: listing_page([{"id": "a", "url": SLUG}]),
        OFFER: offer_page(POSTING | changes),
    }

    assert [offer.url for offer in collect()] == [OFFER]


def test_url_with_control_character_fails(site) -> None:
    with pytest.raises(OfferSourceError, match="Cannot fetch"):
        collect(f"{LISTING}\x01")
    assert site.requests == []
