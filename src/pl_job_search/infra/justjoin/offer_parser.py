"""Read the data of Just Join IT pages."""

from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin

from pl_job_search.application.ports import OfferSourceError
from pl_job_search.domain import Offer
from pl_job_search.infra.web import (
    json_ld_documents,
    read_script_tags,
    reading_site_data,
)


class _NextLinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.href: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a" and attributes.get("aria-label") == "Next":
            self.href = attributes.get("href")


def parse_listing(html: str, url: str) -> tuple[list[dict[str, Any]], str | None]:
    """Return the offer items of a listing page and the absolute URL of the next page."""
    with reading_site_data(url):
        items = next(
            (
                doc["mainEntity"]["itemListElement"]
                for doc in json_ld_documents(read_script_tags(html))
                if isinstance(doc.get("mainEntity"), dict)
                and doc["mainEntity"].get("@type") == "ItemList"
            ),
            None,
        )
    if items is None:
        msg = f"No ItemList JSON-LD found at {url}"
        raise OfferSourceError(msg)
    with reading_site_data(url):
        link = _NextLinkParser()
        link.feed(html)
        next_url = urljoin(url, link.href) if link.href else None
    return items, next_url


def parse_offer(html: str, url: str, item: dict[str, Any], source_url: str) -> Offer:
    """Return the offer of a detail page; the description stays HTML."""
    with reading_site_data(url):
        documents = json_ld_documents(read_script_tags(html))
        posting = next(
            (doc for doc in documents if doc.get("@type") == "JobPosting"),
            None,
        )
        if posting is None:
            msg = f"No JobPosting JSON-LD found at {url}"
            raise OfferSourceError(msg)
        organization = posting.get("hiringOrganization") or {}
        place = posting.get("jobLocation") or {}
        if isinstance(place, list):
            place = place[0] if place else {}
        address = place.get("address") or {}
        return Offer(
            url=url,
            title=posting.get("title") or item.get("name") or "",
            company=organization.get("name"),
            location=address.get("addressLocality"),
            date_posted=posting.get("datePosted"),
            valid_through=posting.get("validThrough"),
            employment_type=posting.get("employmentType"),
            description=posting.get("description"),
            salary=posting.get("baseSalary"),
            source_url=source_url,
        )
