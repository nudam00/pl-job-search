"""Domain model for job offers."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Offer:
    """A job offer collected from a job site.

    `url` is the offer's own page and `source_url` is the listing URL it was collected from.
    """

    url: str
    title: str
    company: str | None
    location: str | None
    date_posted: str | None
    valid_through: str | None
    employment_type: str | None
    description: str | None
    salary: dict[str, Any] | None
    source_url: str
