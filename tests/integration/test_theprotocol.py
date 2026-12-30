import json
import time
from collections.abc import Callable
from contextlib import closing, nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from playwright import sync_api

from pl_job_search.application.ports import OfferSourceError
from pl_job_search.domain import Offer
from pl_job_search.infra.theprotocol import TheProtocolSource
from tests.integration.justjoin_pages import run_collect

SITE = "https://theprotocol.it"
LISTING = f"{SITE}/praca"
OFFER = f"{SITE}/szczegoly/praca/a,oferta,1"

pytestmark = pytest.mark.usefixtures("clock")


class FakeChrome:
    """Stands for Playwright, the browser, its context and its only page."""

    def __init__(self) -> None:
        self.pages: dict[str, str] = {}
        self.visited: list[str] = []
        self.launch_options: dict[str, object] = {}
        self.final_url: str | None = None
        self.missing_state = 0
        self.route_handler: Callable[[object], None] | None = None
        self.events: dict[str, Callable] = {}
        self.closed = False
        self.redirects: list[str] = []
        self.content_reads = 0
        self.chromium = SimpleNamespace(launch=self.launch)

    def launch(self, **kwargs: object) -> "FakeChrome":
        """Start the browser and keep the launch options."""
        self.launch_options = kwargs
        return self

    def new_context(self, **_kwargs: object) -> "FakeChrome":
        """Return the browser context."""
        return self

    def route(self, _pattern: str, handler: Callable[[object], None]) -> None:
        """Keep the request handler."""
        self.route_handler = handler

    def on(self, event: str, handler: Callable) -> None:
        """Keep the event handler."""
        self.events[event] = handler

    def new_page(self) -> "FakeChrome":
        """Return the page."""
        return self

    def goto(self, url: str, **_kwargs: object) -> None:
        """Record the visited URL and report the prepared redirects."""
        self.visited.append(url)
        for redirect in self.redirects:
            self.events["request"](
                SimpleNamespace(
                    url=redirect,
                    redirected_from=object(),
                    frame=SimpleNamespace(parent_frame=None),
                    is_navigation_request=lambda: True,
                )
            )

    @property
    def url(self) -> str:
        """Return the URL of the current page."""
        return self.final_url or self.visited[-1]

    def locator(self, _selector: str) -> "FakeChrome":
        """Return the element matching the selector."""
        return self

    def wait_for(self, **_kwargs: object) -> None:
        """Time out as many times as the test asks for."""
        if self.missing_state:
            self.missing_state -= 1
            msg = "Timeout"
            raise sync_api.TimeoutError(msg)

    def wait_for_timeout(self, milliseconds: float) -> None:
        """Sleep for the given time."""
        time.sleep(milliseconds / 1000)

    def content(self) -> str:
        """Return the HTML of the current page."""
        self.content_reads += 1
        return self.pages[self.visited[-1]]

    def close(self) -> None:
        """Record that the browser was closed."""
        self.closed = True


@pytest.fixture
def chrome(monkeypatch: pytest.MonkeyPatch) -> FakeChrome:
    """Replace Playwright with a fake browser."""
    fake = FakeChrome()
    monkeypatch.setattr(sync_api, "sync_playwright", lambda: nullcontext(fake))
    return fake


def script(attributes: str, document: object) -> str:
    """Return a script tag with the document as JSON."""
    return f"<script {attributes}>{json.dumps(document)}</script>"


def next_data(state: dict[str, object]) -> str:
    """Return the Next.js state of a page."""
    return script('id="__NEXT_DATA__"', {"props": {"pageProps": state}})


def listing_page(*names: str, number: int = 1, count: int = 1) -> str:
    """Return a listing page with the offers."""
    offers = [{"id": name, "offerUrlName": name} for name in names]
    page = {"number": number, "count": count}
    return next_data(
        {"offersResponse": {"page": page, "offers": offers, "offersCount": len(names)}}
    )


def offer_page(document: object) -> str:
    """Return an offer page with the document as JSON-LD."""
    return script('type="application/ld+json"', document)


def collect(url: str = LISTING, known_urls: set[str] | None = None) -> list[Offer]:
    """Collect the unknown offers of a The Protocol listing."""
    with closing(TheProtocolSource()) as source:
        return list(source.collect(url, known_urls or set()))


def one_offer(chrome: FakeChrome) -> None:
    """Prepare a listing with one offer."""
    chrome.pages = {
        LISTING: listing_page("a,oferta,1"),
        OFFER: offer_page({"@type": "JobPosting", "title": "Developer"}),
    }


def test_collects_all_listing_pages_before_offers(chrome: FakeChrome) -> None:
    given = f"{LISTING}?sort=date&pageNumber=2#top"
    first = f"{LISTING}?sort=date"
    second = f"{LISTING}?sort=date&pageNumber=2"
    other = f"{SITE}/szczegoly/praca/b,oferta,2"
    posting = offer_page({"@type": "JobPosting"})
    chrome.pages = {
        first: listing_page("a,oferta,1", count=2),
        second: listing_page("a,oferta,1", "b,oferta,2", number=2, count=2),
        OFFER: posting,
        other: posting,
    }

    offers = collect(given)

    assert chrome.visited == [first, second, OFFER, other]
    assert [offer.source_url for offer in offers] == [given, given]


def test_maps_job_posting_to_offer(chrome: FakeChrome) -> None:
    one_offer(chrome)
    salary = {"currency": "PLN"}
    chrome.pages[OFFER] = offer_page(
        {
            "@graph": [
                {"@type": "Organization"},
                {
                    "@type": "JobPosting",
                    "title": "Developer",
                    "hiringOrganization": {"name": "Example"},
                    "jobLocation": [
                        {"address": {"addressLocality": "Warszawa"}},
                        {"address": {"addressLocality": "Kraków"}},
                    ],
                    "datePosted": "2026-10-01",
                    "validThrough": "2026-11-01",
                    "employmentType": ["FULL_TIME", "CONTRACTOR"],
                    "description": "<p>Build</p><ul><li>APIs</li></ul>",
                    "baseSalary": salary,
                },
            ]
        }
    )

    assert collect() == [
        Offer(
            url=OFFER,
            title="Developer",
            company="Example",
            location="Warszawa, Kraków",
            date_posted="2026-10-01",
            valid_through="2026-11-01",
            employment_type="FULL_TIME, CONTRACTOR",
            description="Build\nAPIs",
            salary=salary,
            source_url=LISTING,
        )
    ]


def test_maps_single_values(chrome: FakeChrome) -> None:
    one_offer(chrome)
    chrome.pages[OFFER] = offer_page(
        {
            "@type": "JobPosting",
            "hiringOrganization": "Example",
            "jobLocation": {"address": {"addressLocality": "Gdańsk"}},
            "employmentType": "FULL_TIME",
        }
    )

    [offer] = collect()

    assert offer.company == "Example"
    assert offer.location == "Gdańsk"
    assert offer.employment_type == "FULL_TIME"


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("http://theprotocol.it/praca", "Unexpected theprotocol.it URL"),
        ("https://other.example/praca", "Unexpected theprotocol.it URL"),
        ("https://theprotocol.it:8443/praca", "Unexpected theprotocol.it URL"),
        ("https://user:pw@theprotocol.it/praca", "Unexpected theprotocol.it URL"),
        ("https://theprotocol.it/kontakt", "Not a The Protocol listing URL"),
    ],
)
def test_rejects_other_urls(chrome: FakeChrome, url: str, message: str) -> None:
    with pytest.raises(OfferSourceError, match=message):
        collect(url)
    assert chrome.visited == []


@pytest.mark.parametrize(
    ("url", "html", "message"),
    [
        (LISTING, next_data({}), "No listing data found"),
        (OFFER, offer_page({}), "No JobPosting data found"),
        (LISTING, listing_page(number=2), "Unexpected The Protocol page"),
    ],
)
def test_missing_data_fails(
    chrome: FakeChrome, url: str, html: str, message: str
) -> None:
    one_offer(chrome)
    chrome.pages[url] = html
    with pytest.raises(OfferSourceError, match=message):
        collect()


def test_refuses_unexpected_offer_url(chrome: FakeChrome) -> None:
    chrome.pages[LISTING] = listing_page("a")

    with pytest.raises(OfferSourceError, match="Unexpected The Protocol offer URL"):
        collect()

    assert chrome.visited == [LISTING]


def test_known_offer_is_not_opened(chrome: FakeChrome) -> None:
    one_offer(chrome)
    assert collect(known_urls={OFFER}) == []
    assert chrome.visited == [LISTING]


def test_waits_for_manual_challenge(
    chrome: FakeChrome, monkeypatch: pytest.MonkeyPatch
) -> None:
    one_offer(chrome)
    chrome.missing_state = 1
    prompt = Mock(return_value="")
    monkeypatch.setattr("builtins.input", prompt)

    assert [offer.url for offer in collect()] == [OFFER]
    prompt.assert_called_once()


def test_closed_input_during_challenge_fails(
    chrome: FakeChrome, monkeypatch: pytest.MonkeyPatch
) -> None:
    one_offer(chrome)
    chrome.missing_state = 1
    monkeypatch.setattr("builtins.input", Mock(side_effect=EOFError))
    with pytest.raises(OfferSourceError, match=r"Cannot read .* in Chrome"):
        collect()


def test_final_url_outside_site_fails(chrome: FakeChrome) -> None:
    one_offer(chrome)
    chrome.final_url = "https://other.example/"
    with pytest.raises(OfferSourceError, match="Unexpected"):
        collect()


@pytest.mark.parametrize(
    ("url", "resource_type", "headers", "navigation", "aborted"),
    [
        ("https://other.example/", "document", {}, True, True),
        (f"{SITE}/logo.png", "image", {}, False, True),
        (f"{SITE}/next", "fetch", {"purpose": "prefetch"}, False, True),
        (f"{SITE}/next", "fetch", {"next-router-prefetch": "1"}, False, True),
        (LISTING, "document", {}, True, False),
        (f"{SITE}/app.js", "script", {}, False, False),
        ("https://challenges.cloudflare.com/a.png", "image", {}, False, False),
        (f"{SITE}/cdn-cgi/a.png", "image", {}, False, False),
    ],
)
def test_navigation_rules(
    chrome: FakeChrome,
    url: str,
    resource_type: str,
    headers: dict[str, str],
    navigation: bool,
    aborted: bool,
) -> None:
    chrome.pages[LISTING] = listing_page()
    collect()
    request = SimpleNamespace(
        url=url,
        resource_type=resource_type,
        headers=headers,
        frame=SimpleNamespace(parent_frame=None),
        is_navigation_request=lambda: navigation,
    )
    route = Mock(request=request)

    chrome.route_handler(route)

    assert route.abort.call_count == int(aborted)
    assert route.continue_.call_count == int(not aborted)


def test_keeps_delay_between_pages(chrome: FakeChrome, clock) -> None:
    one_offer(chrome)
    collect()
    assert clock.sleeps == pytest.approx([5])


def test_close_closes_browser(chrome: FakeChrome) -> None:
    chrome.pages[LISTING] = listing_page()
    source = TheProtocolSource()
    list(source.collect(LISTING, set()))
    assert not chrome.closed

    source.close()

    assert chrome.closed


def test_chrome_uses_its_sandbox(chrome: FakeChrome) -> None:
    chrome.pages[LISTING] = listing_page()
    collect()
    assert chrome.launch_options["chromium_sandbox"] is True


def test_redirect_through_other_site_fails(
    chrome: FakeChrome, monkeypatch: pytest.MonkeyPatch
) -> None:
    one_offer(chrome)
    chrome.redirects = ["https://other.example/"]
    chrome.missing_state = 1
    prompt = Mock(return_value="")
    monkeypatch.setattr("builtins.input", prompt)

    with pytest.raises(OfferSourceError, match="Redirect outside theprotocol"):
        collect()

    prompt.assert_not_called()
    assert chrome.content_reads == 0


def test_redirect_inside_site_is_followed(chrome: FakeChrome) -> None:
    one_offer(chrome)
    chrome.redirects = [f"{SITE}/praca?moved=1"]
    assert [offer.url for offer in collect()] == [OFFER]


@pytest.mark.parametrize(
    ("page_info", "offers"),
    [({"number": 1}, []), ({"number": 1, "count": 1}, [{"id": "a"}])],
)
def test_changed_site_data_is_reported(
    chrome: FakeChrome,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    page_info: dict[str, int],
    offers: list[dict[str, str]],
) -> None:
    listing = {"page": page_info, "offers": offers, "offersCount": len(offers)}
    chrome.pages[LISTING] = next_data({"offersResponse": listing})

    assert run_collect(tmp_path, LISTING) == 1

    assert "the site may have changed" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("places", "location"),
    [
        ([{"address": None}], None),
        ([{"address": {"addressLocality": None}}], None),
        (
            [{"address": None}, {}, {"address": {"addressLocality": "Gdańsk"}}],
            "Gdańsk",
        ),
    ],
)
def test_places_without_locality_are_left_out(
    chrome: FakeChrome, places: list[dict[str, object]], location: str | None
) -> None:
    one_offer(chrome)
    chrome.pages[OFFER] = offer_page({"@type": "JobPosting", "jobLocation": places})

    [offer] = collect()

    assert offer.location == location


def test_browser_closed_during_delay_fails(
    chrome: FakeChrome, monkeypatch: pytest.MonkeyPatch
) -> None:
    one_offer(chrome)
    closed = sync_api.Error("Target page, context or browser has been closed")
    monkeypatch.setattr(chrome, "wait_for_timeout", Mock(side_effect=closed))

    with pytest.raises(OfferSourceError, match=r"Cannot read .* in Chrome"):
        collect()
