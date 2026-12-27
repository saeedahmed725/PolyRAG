"""HTML ``<title>`` fallback for the document metadata title.

Docling exports HTML body content to Markdown but does not carry the
``<title>`` element into the markdown. When the body has no heading, the
pipeline uses :func:`extract_html_title` as the metadata-title fallback, so
heading-less pages still get a useful title.
"""

from __future__ import annotations

import codecs
import re
from html.parser import HTMLParser
from typing import Final

_HEAD_SNIFF_BYTES: Final[int] = 4096
_META_CHARSET_RE: Final[re.Pattern[bytes]] = re.compile(
    rb"""charset\s*=\s*["']?\s*([A-Za-z0-9_.:-]+)""", re.IGNORECASE
)
_BOMS: Final[tuple[tuple[bytes, str], ...]] = (
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)


class _TitleParser(HTMLParser):
    """Capture the text of the first non-empty ``<title>`` element."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._in_title = False
        self._done = False
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title" and not self._done:
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "title" and self._in_title:
            self._in_title = False
            self._done = True

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._parts.append(data)

    @property
    def title(self) -> str | None:
        text = " ".join("".join(self._parts).split())
        return text or None


def _decode_html(data: bytes) -> str:
    for bom, encoding in _BOMS:
        if data.startswith(bom):
            return data.decode(encoding, errors="replace")
    match = _META_CHARSET_RE.search(data[:_HEAD_SNIFF_BYTES])
    if match is not None:
        charset = match.group(1).decode("ascii", errors="ignore")
        try:
            codecs.lookup(charset)
        except LookupError:
            pass
        else:
            return data.decode(charset, errors="replace")
    return data.decode("utf-8", errors="replace")


def extract_html_title(data: bytes | str) -> str | None:
    """Return the first non-empty ``<title>`` text of an HTML document.

    HTML character references are decoded, whitespace runs are collapsed, and
    ``None`` is returned when the document has no usable title.
    """
    text = data if isinstance(data, str) else _decode_html(data)
    parser = _TitleParser()
    parser.feed(text)
    parser.close()
    return parser.title
