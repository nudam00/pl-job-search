"""Read listing URLs and write assessment shortlists as CSV."""

import csv
from pathlib import Path

from pl_job_search.domain import Assessment

SHORTLIST_COLUMNS = (
    "url",
    "title",
    "company",
    "location",
    "score",
    "confidence",
    "date_posted",
    "assessed_at",
)
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_cell(value: object) -> object:
    # A spreadsheet must not read the value as a formula.
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return f"'{value}"
    return value


def read_listings(path: Path) -> list[str]:
    """Read the unique listing URLs from the `url` column."""
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if not reader.fieldnames or "url" not in reader.fieldnames:
            msg = "CSV must have a 'url' column"
            raise ValueError(msg)
        urls = [
            row["url"].strip() for row in reader if row["url"] and row["url"].strip()
        ]
    if not urls:
        msg = "CSV contains no listing URLs"
        raise ValueError(msg)
    return list(dict.fromkeys(urls))


def write_shortlist(path: Path, assessments: list[Assessment]) -> int:
    """Write the selected assessments and return their number."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=SHORTLIST_COLUMNS)
        writer.writeheader()
        for assessment in assessments:
            writer.writerow(
                {
                    name: _safe_cell(getattr(assessment, name))
                    for name in SHORTLIST_COLUMNS
                }
            )
    return len(assessments)
