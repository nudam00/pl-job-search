"""Read text from a PDF CV file."""

import hashlib
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import DependencyError, PyPdfError

from pl_job_search.domain import CandidateProfile


class PdfCvReader:
    """Reads the candidate profile from a PDF CV file."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> CandidateProfile:
        """Return the text of the PDF and the SHA-256 hash of its file."""
        digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        try:
            text = "\n".join(
                page.extract_text() or "" for page in PdfReader(self.path).pages
            ).strip()
        except (PyPdfError, DependencyError) as exc:
            msg = f"Cannot read CV PDF {self.path}: {exc}"
            raise ValueError(msg) from exc
        if not text:
            msg = f"No selectable text in {self.path}; use a text PDF or OCR it first"
            raise ValueError(msg)
        return CandidateProfile(text=text, cv_hash=digest)
