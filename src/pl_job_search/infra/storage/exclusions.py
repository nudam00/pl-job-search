"""Read the exclusions JSON file."""

import json
from pathlib import Path

from pl_job_search.domain import Exclusions

KEYS = {"exclude_title_keywords", "exclude_offer_urls", "exclude_company_keywords"}


def read_exclusions(path: Path) -> Exclusions:
    """Read the three lists of nonempty strings, naming the file in errors."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        msg = f"{path}: {exc}"
        raise ValueError(msg) from exc
    if (
        not isinstance(data, dict)
        or set(data) != KEYS
        or not all(_is_list_of_strings(value) for value in data.values())
    ):
        msg = f"{path}: Exclusions must contain exclude_title_keywords, exclude_offer_urls, and exclude_company_keywords lists of nonempty strings"
        raise ValueError(msg)
    return Exclusions(
        title_keywords=tuple(data["exclude_title_keywords"]),
        company_keywords=tuple(data["exclude_company_keywords"]),
        offer_urls=frozenset(data["exclude_offer_urls"]),
    )


def _is_list_of_strings(value: object) -> bool:
    return isinstance(value, list) and all(
        isinstance(item, str) and item.strip() for item in value
    )
