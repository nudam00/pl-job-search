"""Convert HTML descriptions to plain text."""

from html.parser import HTMLParser


class _TextParser(HTMLParser):
    """Convert a posting's HTML description to plain text."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],  # noqa: ARG002
    ) -> None:
        """Start a new line at `br` and `li`."""
        if tag in {"br", "li"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        """Keep the text."""
        self.parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        """End the line after a block element."""
        if tag in {"div", "h1", "h2", "h3", "h4", "li", "p", "ul"}:
            self.parts.append("\n")

    def text(self) -> str:
        """Return plain text with normalized whitespace."""
        return "\n".join(
            " ".join(line.split())
            for line in "".join(self.parts).splitlines()
            if line.strip()
        )


def html_to_text(html: str) -> str:
    """Return the plain text of HTML, with a line for each block and normalized whitespace."""
    parser = _TextParser()
    parser.feed(html)
    # Flushes text that the parser holds back, such as an ending `R&D`.
    parser.close()
    return parser.text()
