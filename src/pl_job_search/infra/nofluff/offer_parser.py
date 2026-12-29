"""Read the server state of No Fluff Jobs pages."""

import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from pl_job_search.domain import Offer
from pl_job_search.infra.web import TextParser, read_script_tags, reading_site_data


def parse_listing(html: str, url: str) -> dict[str, Any]:
    """Return the listing data of a listing page."""
    with reading_site_data(url):
        listing = next(
            (
                value
                for value in _server_state(html).values()
                if isinstance(value, dict)
                and "exactMatchesPages" in value
                and "postings" in value
            ),
            None,
        )
    if listing is None:
        msg = f"No listing data found at {url}"
        raise ValueError(msg)
    return listing


def parse_offer(html: str, url: str, source_url: str) -> Offer:
    """Return the offer of a detail page with a plain text description."""
    slug = urlsplit(url).path.removeprefix("/pl/job/")
    with reading_site_data(url):
        posting = next(
            (
                value
                for key, value in _server_state(html).items()
                if isinstance(value, dict)
                and (key.startswith("/posting/") or value.get("postingUrl") == slug)
            ),
            None,
        )
        if posting is None:
            msg = f"No posting data found at {url}"
            raise ValueError(msg)
        places = (posting.get("location") or {}).get("places") or []
        salary = (posting.get("essentials") or {}).get("originalSalary")
        return Offer(
            url=url,
            title=posting.get("title") or "",
            company=(posting.get("company") or {}).get("name"),
            location=places[0].get("city") if places else None,
            date_posted=_date(posting.get("posted")),
            valid_through=posting.get("expiresAt"),
            employment_type=", ".join(
                (posting.get("essentials") or {})
                .get("originalSalary", {})
                .get("types", {})
            ),
            description=_description(posting),
            salary=salary,
            source_url=source_url,
        )


def _server_state(html: str) -> dict[str, Any]:
    states = [
        json.loads(tag.content)
        for tag in read_script_tags(html)
        if tag.id == "serverApp-state"
    ]
    return states[-1] if states else {}


def _date(milliseconds: float | None) -> str | None:
    if not milliseconds:
        return None
    return datetime.fromtimestamp(milliseconds / 1000, UTC).date().isoformat()


def _description(posting: dict[str, Any]) -> str:
    requirements = posting.get("requirements") or {}
    parts = (
        requirements.get("description"),
        (posting.get("details") or {}).get("description"),
        "Required: "
        + ", ".join(item["value"] for item in requirements.get("musts", [])),
        "Preferred: "
        + ", ".join(item["value"] for item in requirements.get("nices", [])),
    )
    parser = TextParser()
    parser.feed("\n".join(part for part in parts if part))
    return parser.text()
