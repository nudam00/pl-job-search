"""Read the script tags of an HTML page."""

import json
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any


@dataclass(frozen=True)
class ScriptTag:
    """One script element with its `id`, `type` and text."""

    id: str | None
    type: str | None
    content: str


class _ScriptTagParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[ScriptTag] = []
        self._attributes: dict[str, str | None] | None = None
        self._buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script":
            self._attributes = dict(attrs)
            self._buffer = []

    def handle_data(self, data: str) -> None:
        if self._attributes is not None:
            self._buffer.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._attributes is not None:
            self.tags.append(
                ScriptTag(
                    self._attributes.get("id"),
                    self._attributes.get("type"),
                    "".join(self._buffer),
                )
            )
            self._attributes = None


def read_script_tags(html: str) -> list[ScriptTag]:
    """Return the script elements in document order."""
    parser = _ScriptTagParser()
    parser.feed(html)
    return parser.tags


def json_ld_documents(tags: list[ScriptTag]) -> list[Any]:
    """Decode the JSON-LD scripts."""
    return [
        json.loads(tag.content) for tag in tags if tag.type == "application/ld+json"
    ]
