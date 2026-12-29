"""Check URLs of job sites."""

from urllib.parse import SplitResult, urlsplit

from pl_job_search.application.ports import OfferSourceError


def check_site_url(url: str, host: str) -> SplitResult:
    """Accept only a plain HTTPS URL of the given host.

    Args:
        url (str): The URL to check.
        host (str): The only hostname allowed.

    Returns:
        SplitResult: The parts of the URL.

    Raises:
        OfferSourceError: If the URL has another scheme, host or port, or contains credentials.

    """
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
