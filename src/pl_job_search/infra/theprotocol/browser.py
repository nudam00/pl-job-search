"""Read The Protocol pages in installed Chrome with manual challenges."""

from concurrent.futures import Future
from contextlib import ExitStack
from threading import Thread
from urllib.parse import urlsplit

import structlog
from playwright import sync_api

from pl_job_search.application.ports import OfferSourceError
from pl_job_search.infra.web import RequestSpacing, check_site_url

log = structlog.get_logger(__name__)
HOST = "theprotocol.it"


class ChromeSession:
    """A temporary Chrome session, started on the first read, with `delay_seconds` between pages."""

    def __init__(self, delay_seconds: float) -> None:
        self._spacing = RequestSpacing(delay_seconds)
        self._resources = ExitStack()
        self._page: sync_api.Page | None = None
        self._foreign_redirect: str | None = None

    def close(self) -> None:
        """Close Chrome and the Playwright runtime."""
        self._resources.close()
        self._page = None

    def read_page(self, url: str) -> str:
        """Return the HTML of the page, asking the user to complete a challenge if one appears."""
        check_site_url(url, HOST)
        try:
            self._wait_for_delay()
            page = self._page or self._start()
            self._foreign_redirect = None
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            self._check_redirects()
            self._wait_for_data(page, url)
            self._check_redirects()
            check_site_url(page.url, HOST)
            return page.content()
        except (sync_api.Error, EOFError, OSError) as exc:
            msg = f"Cannot read {url} in Chrome: {exc}"
            raise OfferSourceError(msg) from exc
        finally:
            self._spacing.mark()

    def _wait_for_delay(self) -> None:
        page = self._page
        # While Chrome is open, Playwright's event loop must keep running.
        self._spacing.wait(
            None
            if page is None
            else lambda seconds: page.wait_for_timeout(seconds * 1000)
        )

    def _start(self) -> sync_api.Page:
        playwright = self._resources.enter_context(sync_api.sync_playwright())
        browser = playwright.chromium.launch(
            channel="chrome", headless=False, chromium_sandbox=True
        )
        self._resources.callback(browser.close)
        context = browser.new_context(service_workers="block")
        context.route("**/*", self._allow_navigation)
        context.on("request", self._record_redirect)
        self._page = context.new_page()
        return self._page

    def _wait_for_data(self, page: sync_api.Page, url: str) -> None:
        state = page.locator("script#__NEXT_DATA__")
        try:
            state.wait_for(state="attached", timeout=10000)
        except sync_api.TimeoutError:
            log.warning("protocol_manual_verification_required", url=url)
            self._wait_for_confirmation(
                page,
                "Complete any challenge in Chrome, then press Enter here when the page is visible: ",
            )
            state.wait_for(state="attached", timeout=10000)

    def _allow_navigation(self, route: sync_api.Route) -> None:
        request = route.request
        if request.is_navigation_request() and request.frame.parent_frame is None:
            try:
                check_site_url(request.url, HOST)
            except OfferSourceError:
                log.warning("protocol_navigation_blocked", url=request.url)
                route.abort()
                return
        if self._is_unneeded(request):
            route.abort()
            return
        route.continue_()

    @staticmethod
    def _is_unneeded(request: sync_api.Request) -> bool:
        parsed = urlsplit(request.url)
        if parsed.hostname == "challenges.cloudflare.com" or parsed.path.startswith(
            "/cdn-cgi/"
        ):
            return False
        return (
            request.resource_type in {"image", "media", "font"}
            or "prefetch" in request.headers.get("purpose", "").casefold()
            or "prefetch" in request.headers.get("sec-purpose", "").casefold()
            or request.headers.get("next-router-prefetch") == "1"
        )

    def _record_redirect(self, request: sync_api.Request) -> None:
        # The route handler may not see server redirects, so they are checked here.
        if (
            request.is_navigation_request()
            and request.redirected_from is not None
            and request.frame.parent_frame is None
        ):
            try:
                check_site_url(request.url, HOST)
            except OfferSourceError:
                self._foreign_redirect = self._foreign_redirect or request.url

    def _check_redirects(self) -> None:
        if self._foreign_redirect is not None:
            msg = f"Redirect outside theprotocol.it: {self._foreign_redirect}"
            raise OfferSourceError(msg)

    @staticmethod
    def _wait_for_confirmation(page: sync_api.Page, prompt: str) -> None:
        confirmation: Future[None] = Future()

        def read_input() -> None:
            try:
                input(prompt)
            except (EOFError, OSError) as exc:
                confirmation.set_exception(exc)
            else:
                confirmation.set_result(None)

        Thread(target=read_input, daemon=True).start()
        # Intercepted navigation needs Playwright's event loop even during the prompt.
        while not confirmation.done():
            page.wait_for_timeout(100)
        confirmation.result()
