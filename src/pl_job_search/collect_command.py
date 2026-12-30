"""The `collect` command: save new job offers from listing pages."""

from contextlib import ExitStack
from pathlib import Path

import structlog

from .application import collect_offers
from .domain import Offer
from .infra.justjoin import JustJoinSource
from .infra.nofluff import NoFluffSource
from .infra.storage import JsonlStore, read_listings
from .infra.theprotocol import TheProtocolSource

log = structlog.get_logger(__name__)


def collect(listings: Path, output: Path) -> int:
    """Append new offers to the JSONL file; return 0 on success, 1 on failure, 130 if interrupted."""
    try:
        urls = read_listings(listings)
        store = JsonlStore(output, Offer)
        existing = store.read(missing_ok=True)
        known = len({offer.url for offer in existing})
        with ExitStack() as resources:
            just_join_source = JustJoinSource()
            resources.callback(just_join_source.close)
            nofluff_source = NoFluffSource()
            resources.callback(nofluff_source.close)
            protocol_source = TheProtocolSource()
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
    log.info(
        "offers_saved",
        new=len(offers) - known,
        total=len(offers),
        output=str(output),
    )
    return 0
