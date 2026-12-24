"""HTML mail to readable plain text, standard library only.

Graph is asked for plain text, so this is the fallback for a mailbox that answers with HTML
anyway. What matters is that the words a person would read survive in order, and that style
sheets, scripts and comments, which nobody reads, do not.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

SKIPPED = {"style", "script", "head", "title", "noscript", "template"}
BREAKS = {
    "p", "div", "tr", "table", "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6",
    "blockquote", "section", "article", "header", "footer", "pre", "hr",
}  # fmt: skip
_SPACES = re.compile(r"[ \t\r\f\v\u00a0\u200b\u200c\ufeff]+")
_MANY_LINES = re.compile(r"\n{3,}")


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._skip: str | None = None  # the skipped element we are inside
        self._depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skip is not None:
            self._depth += tag == self._skip
        elif tag in SKIPPED:
            self._skip, self._depth = tag, 1
        elif tag == "br":
            self.out.append("\n")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag in ("td", "th"):
            self.out.append(" ")
        elif tag in BREAKS:
            self.out.append("\n")
        elif tag == "body":
            self.out.clear()  # an unclosed head can't have left anything worth keeping

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skip is None and (tag == "br" or tag in BREAKS):
            self.out.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self._skip is not None:
            if tag == self._skip:
                self._depth -= 1
            if self._depth <= 0 or (self._skip == "head" and tag == "html"):
                self._skip = None
        elif tag in BREAKS:
            self.out.append("\n\n" if tag == "p" else "\n")

    def handle_data(self, data: str) -> None:
        if self._skip is None:
            self.out.append(re.sub(r"\s*\n\s*", " ", data))


def html_to_text(html: str) -> str:
    # A head that is never closed would otherwise hide the whole message.
    if re.search(r"<body\b", html, re.I):
        html = re.sub(r"^.*?(?=<body\b)", "", html, count=1, flags=re.I | re.S)
    parser = _Text()
    parser.feed(html)
    parser.close()
    lines = (_SPACES.sub(" ", line).strip() for line in "".join(parser.out).split("\n"))
    return _MANY_LINES.sub("\n\n", "\n".join(lines)).strip()
