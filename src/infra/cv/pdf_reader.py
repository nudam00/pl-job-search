"""Read text from a PDF CV file."""

import hashlib
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError


class PdfCvReader:
    """Reads text from a PDF CV file file."""

    def __init__(self, path: Path) -> None:
        """Initialize the PdfCvReader with the path to the PDF file.

        Args:
            path (Path): The path to the PDF CV file.

        """
        self.path = path

    def read(self) -> tuple[str, str]:
        """Read the text from the PDF CV file.

        Returns:
            tuple[str, str]: A tuple containing the SHA-256 hash of the PDF file and the extracted text.

        """
        digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        try:
            text = "\n".join(
                page.extract_text() or "" for page in PdfReader(self.path).pages
            ).strip()
        except PdfReadError as exc:
            msg = f"Cannot read CV PDF {self.path}: {exc}"
            raise ValueError(msg) from exc
        if not text:
            msg = f"No selectable text in {self.path}; use a text PDF or OCR it first"
            raise ValueError(msg)
        return digest, text
