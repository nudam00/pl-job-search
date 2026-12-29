import json

import pytest

from pl_job_search.application.ports import OfferSourceError
from pl_job_search.infra.web.script_tags import json_ld_documents, read_script_tags
from pl_job_search.infra.web.site_client import SiteClient
from pl_job_search.infra.web.spacing import RequestSpacing


def test_spacing_waits_for_the_rest_of_the_delay(clock) -> None:
    spacing = RequestSpacing(5)
    spacing.wait()
    spacing.mark()
    clock.now += 2

    spacing.wait()

    assert clock.sleeps == pytest.approx([3])


def test_spacing_uses_the_given_sleep(clock) -> None:
    spacing = RequestSpacing(5)
    spacing.mark()
    waits: list[float] = []

    spacing.wait(waits.append)

    assert waits == pytest.approx([5])
    assert clock.sleeps == []


def test_request_refuses_foreign_url_without_sending(site) -> None:
    client = SiteClient("justjoin.it", "en", 0)

    with pytest.raises(OfferSourceError, match=r"Unexpected justjoin\.it URL"):
        client.request("GET", "https://other.example/")

    client.close()
    assert site.requests == []


@pytest.mark.parametrize("state_first", [True, False])
def test_script_tags_keep_next_state_and_json_ld_separate(state_first: bool) -> None:
    state = {"props": {"pageProps": {"offersResponse": {}}}}
    posting = {"@type": "JobPosting", "title": "Python Developer"}
    state_script = (
        f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(state)}'
        "</script>"
    )
    posting_script = (
        f'<script type="application/ld+json">{json.dumps(posting)}</script>'
    )
    ordered = [state_script, posting_script]
    if not state_first:
        ordered.reverse()
    html = "<script>let a = '<p>';</script>".join(ordered)

    tags = read_script_tags(html)

    assert [json.loads(t.content) for t in tags if t.id == "__NEXT_DATA__"] == [state]
    assert json_ld_documents(tags) == [posting]
