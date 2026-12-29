"""Build the input that both scorers send."""

import json

from pl_job_search.domain import CandidateProfile, Offer


def offer_input(profile: CandidateProfile, offer: Offer) -> str:
    """Return the CV and the offer as JSON text."""
    return json.dumps(
        {
            "cv": profile.text,
            "offer_title": offer.title,
            "offer_description": offer.description,
        },
        ensure_ascii=False,
    )
