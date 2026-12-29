from dataclasses import dataclass
from pathlib import Path

import pytest

from src.collect_cli import main
from src.infra.storage import JsonlStore


@dataclass(frozen=True)
class Record:
    """A minimal record to store."""

    name: str


def test_append_after_missing_final_newline_keeps_both_records(tmp_path: Path) -> None:
    path = tmp_path / "records.jsonl"
    path.write_text('{"name": "one"}', encoding="utf-8")
    store = JsonlStore(path, Record)
    store.append(Record("two"))
    assert store.read() == [Record("one"), Record("two")]


def test_failed_write_keeps_old_file(tmp_path: Path) -> None:
    path = tmp_path / "records.jsonl"
    store = JsonlStore(path, Record)
    store.write([Record("old")])

    with pytest.raises(TypeError):
        store.write([Record("new"), "not a record"])

    assert store.read() == [Record("old")]
    assert list(tmp_path.iterdir()) == [path]


def test_missing_file_is_empty_when_allowed(tmp_path: Path) -> None:
    assert JsonlStore(tmp_path / "none.jsonl", Record).read(missing_ok=True) == []


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        ("name\nexample\n", "CSV must have a 'url' column"),
        ("url\n\n  \n", "CSV contains no listing URLs"),
    ],
)
def test_invalid_listings_csv_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    contents: str,
    message: str,
) -> None:
    listings = tmp_path / "listings.csv"
    listings.write_text(contents, encoding="utf-8")
    output = tmp_path / "offers.jsonl"
    monkeypatch.setattr("sys.argv", ["collect", str(listings), str(output)])

    assert main() == 1

    assert message in capsys.readouterr().err
    assert not output.exists()
