"""Read and write JSONL files."""

import json
import os
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Generic, TypeVar, cast, get_type_hints

T = TypeVar("T")


class JsonlStore(Generic[T]):
    """Read and write JSONL files for records of type T."""

    def __init__(self, path: Path, record_type: type[T]) -> None:
        self.path = path
        self.record_type = record_type

    def read(self, *, missing_ok: bool = False) -> list[T]:
        """Read all records; `ValueError` names the file and the broken line."""
        if missing_ok and not self.path.exists():
            return []
        try:
            text = self.path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            msg = f"{self.path}: {exc}"
            raise ValueError(msg) from exc
        # str.splitlines would also split on separators that JSON strings may hold.
        return [
            self._record(line, number)
            for number, line in enumerate(text.split("\n"), start=1)
            if line.strip()
        ]

    def _record(self, line: str, number: int) -> T:
        try:
            record = self._build(json.loads(line))
        except (TypeError, ValueError) as exc:
            msg = f"{self.path}, line {number}: {exc}"
            raise ValueError(msg) from exc
        return record

    def _build(self, data: object) -> T:
        if not isinstance(data, dict):
            msg = "record is not a JSON object"
            raise TypeError(msg)
        record = self.record_type(**cast("dict[str, Any]", data))
        # Optional fields stay unchecked, so that existing files remain readable.
        for name, hint in get_type_hints(self.record_type).items():
            value = getattr(record, name)
            if hint is str and not isinstance(value, str):
                msg = f"{name} must be a string"
                raise TypeError(msg)
            if hint is float and (
                isinstance(value, bool) or not isinstance(value, int | float)
            ):
                msg = f"{name} must be a number"
                raise TypeError(msg)
        return record

    def append(self, record: T) -> None:
        """Durably append one record to the file."""
        if isinstance(record, type) or not is_dataclass(record):
            msg = "JSONL records must be dataclass instances"
            raise TypeError(msg)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a+b") as file:
            if file.tell():
                file.seek(-1, os.SEEK_END)
                if file.read(1) != b"\n":
                    file.write(b"\n")
            file.write(
                (json.dumps(asdict(record), ensure_ascii=False) + "\n").encode("utf-8")
            )
            file.flush()
            os.fsync(file.fileno())
