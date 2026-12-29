"""Check URLs of job sites."""

from urllib.parse import SplitResult, urlsplit

from pl_job_search.application.ports import OfferSourceError


def check_site_url(url: str, host: str) -> SplitResult:
    """Return the parts of a plain HTTPS URL of the host, raising `OfferSourceError` for any other URL."""
    msg = f"Unexpected {host} URL: {url}"
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise OfferSourceError(msg) from exc
    if (
        parsed.scheme != "https"
        or parsed.hostname != host
        or port not in {None, 443}
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise OfferSourceError(msg)
    return parsed
