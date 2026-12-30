"""Read The Protocol's embedded listing and offer data."""

import json
from typing import Any

from pl_job_search.application.ports import OfferSourceError
from pl_job_search.domain import Offer
from pl_job_search.infra.web import (
    html_to_text,
    json_ld_documents,
    read_script_tags,
    reading_site_data,
)


def parse_listing(html: str, url: str) -> dict[str, Any]:
    """Return the listing data from the Next.js state of a listing page."""
    with reading_site_data(url):
        listing = _page_props(html).get("offersResponse")
    if (
        not isinstance(listing, dict)
        or not {"page", "offers", "offersCount"} <= listing.keys()
    ):
        msg = f"No listing data found at {url}"
        raise OfferSourceError(msg)
    return listing


def parse_offer(html: str, url: str, source_url: str) -> Offer:
    """Return the offer from the first JobPosting of a detail page, with a plain text description."""
    with reading_site_data(url):
        postings = _job_postings(json_ld_documents(read_script_tags(html)))
        if not postings:
            msg = f"No JobPosting data found at {url}"
            raise OfferSourceError(msg)
        posting = postings[0]
        company = posting.get("hiringOrganization") or {}
        places = posting.get("jobLocation") or []
        places = places if isinstance(places, list) else [places]
        employment = posting.get("employmentType")
        localities = (
            (place.get("address") or {}).get("addressLocality") for place in places
        )
        return Offer(
            url=url,
            title=posting.get("title") or "",
            company=company if isinstance(company, str) else company.get("name"),
            location=", ".join(dict.fromkeys(filter(None, localities))) or None,
            date_posted=posting.get("datePosted"),
            valid_through=posting.get("validThrough"),
            employment_type=(
                ", ".join(employment) if isinstance(employment, list) else employment
            ),
            description=html_to_text(posting.get("description") or ""),
            salary=posting.get("baseSalary"),
            source_url=source_url,
        )


def _page_props(html: str) -> dict[str, Any]:
    states = [
        json.loads(tag.content).get("props", {}).get("pageProps", {})
        for tag in read_script_tags(html)
        if tag.id == "__NEXT_DATA__"
    ]
    return states[-1] if states else {}


def _job_postings(documents: list[Any]) -> list[dict[str, Any]]:
    # Keeps document order and searches nested graphs.
    postings: list[dict[str, Any]] = []
    pending = list(reversed(documents))
    while pending:
        value = pending.pop()
        if isinstance(value, list):
            pending.extend(reversed(value))
        elif isinstance(value, dict):
            types = value.get("@type", [])
            if types == "JobPosting" or (
                isinstance(types, list) and "JobPosting" in types
            ):
                postings.append(value)
            else:
                pending.extend(reversed(value.values()))
    return postings
