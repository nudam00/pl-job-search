"""Domain model for the candidate."""

from dataclasses import dataclass


@dataclass(frozen=True, kw_only=True)
class CandidateProfile:
    """The text of the candidate's CV and the SHA-256 hash of its file."""

    text: str
    cv_hash: str
