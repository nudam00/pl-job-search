"""The `collect` command: save new job offers from listing pages."""

from contextlib import ExitStack
from pathlib import Path

import structlog

from .application import collect_offers
from .domain import Offer
from .infra.justjoin import JustJoinHtmlSource
from .infra.nofluff import NoFluffHtmlSource
from .infra.storage import CsvStore, JsonlStore
from .infra.theprotocol import TheProtocolBrowserSource

log = structlog.get_logger(__name__)


def collect(listings: Path, output: Path) -> int:
    """Collect new job offers into a persistent JSON Lines file.

    Args:
        listings (Path): A CSV file with a 'url' column of listing pages.
        output (Path): The JSONL file that new offers are appended to.

    Returns:
        int: 0 on success, 1 on failure, 130 if the run was interrupted.

    """
    try:
        urls = CsvStore.read_listings(listings)
        store = JsonlStore(output, Offer)
        existing = store.read(missing_ok=True)
        with ExitStack() as resources:
            just_join_source = JustJoinHtmlSource()
            resources.callback(just_join_source.close)
            nofluff_source = NoFluffHtmlSource()
            resources.callback(nofluff_source.close)
            protocol_source = TheProtocolBrowserSource()
            resources.callback(protocol_source.close)
            offers = collect_offers(
                urls,
                {
                    "justjoin.it": just_join_source,
                    "nofluffjobs.com": nofluff_source,
                    "theprotocol.it": protocol_source,
                },
                existing,
                store.append,
            )
    except (OSError, ValueError, RuntimeError) as exc:
        log.error("offer_collection_failed", error=str(exc))  # noqa: TRY400
        return 1
    except KeyboardInterrupt:
        log.info("offer_collection_cancelled")
        return 130
    log.info("offers_saved", count=len(offers), output=str(output))
    return 0
