import json
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest

from pl_job_search.application.ports import OfferSourceError
from pl_job_search.cli import main
from pl_job_search.domain import Offer
from pl_job_search.infra.justjoin import JustJoinSource
from tests.integration.justjoin_pages import (
    LISTING,
    OFFER_ONE,
    html_page,
    listing_page,
    next_link,
    page,
    run_collect,
)

pytestmark = pytest.mark.usefixtures("clock")


def collect(url: str = LISTING) -> list[Offer]:
    """Collect all offers of a Just Join IT listing."""
    with closing(JustJoinSource()) as source:
        return list(source.collect(url, set()))


def test_rejects_untrusted_offer_url_from_page(site) -> None:
    listing_html = page(
        {
            "mainEntity": {
                "@type": "ItemList",
                "itemListElement": [{"url": "file:///tmp/private"}],
            }
        }
    )
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        listings = root / "listings.csv"
        listings.write_text(f"url\n{LISTING}\n", encoding="utf-8")
        site.pages[LISTING] = html_page(listing_html)
        assert main(["collect", str(listings), str(root / "offers.jsonl")]) == 1
        assert [str(request.url) for request in site.requests] == [LISTING]
        assert list(root.glob("*.jsonl")) == []


def test_http_redirect_is_not_followed(site) -> None:
    site.pages[LISTING] = httpx.Response(
        302, headers={"Location": "https://other.example/private"}
    )
    with pytest.raises(OfferSourceError, match="Cannot fetch"):
        collect()
    assert len(site.requests) == 1


def test_reuses_http_client_for_multiple_pages(
    site, monkeypatch: pytest.MonkeyPatch
) -> None:
    site.pages = {
        LISTING: html_page(listing_page(OFFER_ONE)),
        OFFER_ONE: html_page(page({"@type": "JobPosting", "title": "AI"})),
    }
    clients: list[httpx.Client] = []
    create_client = httpx.Client

    def create(**kwargs: object) -> httpx.Client:
        """Create a real HTTP client and keep it for inspection."""
        clients.append(create_client(**kwargs))
        return clients[-1]

    factory = Mock(side_effect=create)
    monkeypatch.setattr(httpx, "Client", factory)

    collect()

    factory.assert_called_once()
    assert len(site.requests) == 2
    assert clients[0].is_closed


@pytest.mark.parametrize(
    ("href", "message"),
    [
        (LISTING, "Pagination loop"),
        ("/job-offers/remote", "Unexpected next page URL"),
        ("//[", "the site may have changed"),
    ],
)
def test_just_join_pagination(site, href: str, message: str) -> None:
    site.pages[LISTING] = html_page(listing_page(next_link=next_link(href)))
    with pytest.raises(OfferSourceError, match=message):
        collect()


@pytest.mark.parametrize(
    ("listing", "offer_page", "message"),
    [
        (page({}), "", "No ItemList"),
        (listing_page(OFFER_ONE), page({}), "No JobPosting"),
    ],
)
def test_missing_json_ld_fails(
    site, listing: str, offer_page: str, message: str
) -> None:
    site.pages = {LISTING: html_page(listing), OFFER_ONE: html_page(offer_page)}
    with pytest.raises(OfferSourceError, match=message):
        collect()


def test_first_location_and_html_description_are_saved(site, tmp_path: Path) -> None:
    posting = {
        "@type": "JobPosting",
        "title": "AI Engineer",
        "jobLocation": [
            {"address": {"addressLocality": "Warsaw"}},
            {"address": {"addressLocality": "Gdansk"}},
        ],
        "description": "<p>Build <b>AI</b></p>",
    }
    site.pages = {
        LISTING: html_page(listing_page(OFFER_ONE)),
        OFFER_ONE: html_page(page(posting)),
    }

    assert run_collect(tmp_path) == 0

    saved = json.loads((tmp_path / "offers.jsonl").read_text(encoding="utf-8"))
    assert saved["location"] == "Warsaw"
    assert saved["description"] == "<p>Build <b>AI</b></p>"


@pytest.mark.parametrize(
    "origin",
    [
        "https://justjoin.it:8443",
        "https://user:pw@justjoin.it",
        "https://justjoin.it:bad",
    ],
)
@pytest.mark.parametrize("place", ["listing", "offer", "next link"])
def test_rejects_foreign_port_and_credentials(site, origin: str, place: str) -> None:
    listing = LISTING
    foreign = f"{origin}/job-offers/all-locations/ai?page=2"
    if place == "listing":
        listing = foreign
    elif place == "offer":
        site.pages[LISTING] = html_page(listing_page(f"{origin}/job-offer/one"))
    else:
        site.pages[LISTING] = html_page(listing_page(next_link=next_link(foreign)))
    with pytest.raises(OfferSourceError, match="URL"):
        collect(listing)
    assert len(site.requests) == (0 if place == "listing" else 1)


@pytest.mark.parametrize(
    ("listing", "offer_page"),
    [
        (page({"mainEntity": {"@type": "ItemList", "itemListElement": [{}]}}), ""),
        (listing_page(OFFER_ONE), page([])),
    ],
)
def test_changed_site_data_is_reported(
    site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    listing: str,
    offer_page: str,
) -> None:
    site.pages = {LISTING: html_page(listing), OFFER_ONE: html_page(offer_page)}

    assert run_collect(tmp_path) == 1

    assert "the site may have changed" in capsys.readouterr().err


def test_refuses_offer_url_outside_job_offers(site) -> None:
    site.pages[LISTING] = html_page(listing_page("https://justjoin.it/other"))

    with pytest.raises(OfferSourceError, match="Unexpected offer URL"):
        collect()

    assert len(site.requests) == 1


@pytest.mark.parametrize("item", [{}, {"url": 5}, {"url": []}])
def test_missing_or_non_text_url_is_reported(site, item: dict[str, object]) -> None:
    items = {"@type": "ItemList", "itemListElement": [item]}
    site.pages[LISTING] = html_page(page({"mainEntity": items}))

    with pytest.raises(OfferSourceError, match="the site may have changed"):
        collect()
