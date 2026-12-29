"""Report data of a job site that no longer has the expected shape."""

import json
from collections.abc import Generator
from contextlib import contextmanager

from pl_job_search.application.ports import OfferSourceError


@contextmanager
def reading_site_data(url: str) -> Generator[None]:
    """Turn errors from reading unexpected page data into `OfferSourceError`."""
    try:
        yield
    except (
        LookupError,
        TypeError,
        AttributeError,
        OverflowError,
        json.JSONDecodeError,
    ) as exc:
        msg = f"Unexpected data at {url}; the site may have changed"
        raise OfferSourceError(msg) from exc
