"""Absolute source offsets for splitter output and re-formatted section lines.

``MarkdownHeaderTextSplitter`` strips headers and re-joins remaining lines with
``"  \\n"``, so its section text is not a verbatim slice of the cleaned
document. A line map links each section line back to its original line, and
:func:`split_and_map` translates splitter pieces back to absolute character
offsets in the cleaned document. LangChain's ``add_start_index`` is not used
because it is section-relative.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.ingestion.chunking.errors import MappingError
from app.ingestion.chunking.tokens import CHUNK_OVERLAP, TokenCounter

Line = tuple[int, int, str]
ChunkPiece = tuple[str, int, int]


@dataclass(frozen=True)
class LineMap:
    """Mapping of one re-formatted section line back to the original document."""

    sec_start: int
    sec_end: int
    text_len: int
    orig_start: int


def iter_lines(text: str) -> Iterator[Line]:
    """Yield ``(start, end, raw_line)`` for every ``\\n``-separated line."""
    position = 0
    for raw in text.split("\n"):
        yield position, position + len(raw), raw
        position += len(raw) + 1


def _printable_line(line: str) -> str:
    """Apply LangChain's line transform: strip, then drop non-printable chars."""
    return "".join(ch for ch in line.strip() if ch.isprintable())


def map_section_lines(
    section_text: str,
    orig_lines: Sequence[Line],
    cursor: int,
) -> tuple[list[LineMap], int]:
    """Map re-formatted section lines back to the original document lines.

    ``cursor`` is the first original line not consumed by previous sections;
    it only moves forward because section lines keep the original order.
    """
    line_maps: list[LineMap] = []
    for sec_start, sec_end, sec_raw in iter_lines(section_text):
        section_line = sec_raw.rstrip()
        if not section_line:
            continue
        found = False
        while cursor < len(orig_lines):
            orig_start, _orig_end, orig_raw = orig_lines[cursor]
            if _printable_line(orig_raw) == section_line:
                leading = len(orig_raw) - len(orig_raw.lstrip())
                line_maps.append(
                    LineMap(
                        sec_start=sec_start,
                        sec_end=sec_end,
                        text_len=len(section_line),
                        orig_start=orig_start + leading,
                    )
                )
                cursor += 1
                found = True
                break
            cursor += 1
        if not found:
            raise MappingError(f"could not map section line back to source: {sec_raw[:60]!r}")
    return line_maps, cursor


def _map_offset(line_maps: Sequence[LineMap], offset: int, *, is_end: bool) -> int:
    """Translate an offset inside re-formatted section text to the original."""
    if not line_maps:
        raise MappingError("cannot map an offset without line mappings")
    for index, line in enumerate(line_maps):
        text_end = line.sec_start + line.text_len
        if line.sec_start <= offset <= text_end:
            return line.orig_start + (offset - line.sec_start)
        if text_end < offset < line.sec_end:
            # Offset falls in stripped/replaced whitespace at the line tail.
            return line.orig_start + line.text_len
        if offset < line.sec_start:
            if not is_end or index == 0:
                return line.orig_start
            previous = line_maps[index - 1]
            return previous.orig_start + previous.text_len
    last = line_maps[-1]
    return last.orig_start + last.text_len


def map_range(line_maps: Sequence[LineMap], start: int, end: int) -> tuple[int, int]:
    """Translate a section range ``[start, end)`` to an absolute source range."""
    return (
        _map_offset(line_maps, start, is_end=False),
        _map_offset(line_maps, end, is_end=True),
    )


def split_with_offsets(
    splitter: RecursiveCharacterTextSplitter,
    text: str,
    token_counter: TokenCounter,
    max_overlap_tokens: int,
) -> list[ChunkPiece]:
    """Return ``(chunk, start, end)`` for ``splitter.split_text(text)``.

    Chunks are identical to the splitter output; offsets are character ranges
    in ``text``. A chunk is located from the previous chunk start onward, as
    long as its overlap with the previous chunk stays within
    ``max_overlap_tokens`` tokens (the splitter's overlap is token-based).
    """
    chunks = splitter.split_text(text)
    result: list[ChunkPiece] = []
    previous = ""
    previous_start = 0
    for chunk in chunks:
        if not chunk:
            continue
        if not result:
            start = text.find(chunk)
        else:
            previous_end = previous_start + len(previous)
            start = -1
            candidate = text.find(chunk, previous_start + 1)
            while candidate != -1:
                overlap_chars = max(0, previous_end - candidate)
                overlap_tokens = token_counter(text[candidate:previous_end]) if overlap_chars else 0
                if overlap_tokens <= max_overlap_tokens:
                    start = candidate
                    break
                candidate = text.find(chunk, candidate + 1)
        if start < 0:
            raise MappingError(f"could not locate chunk in source text: {chunk[:60]!r}")
        result.append((chunk, start, start + len(chunk)))
        previous, previous_start = chunk, start
    return result


def split_and_map(
    text: str,
    base_offset: int,
    line_maps: Sequence[LineMap],
    splitter: RecursiveCharacterTextSplitter,
    token_counter: TokenCounter,
    max_overlap_tokens: int = CHUNK_OVERLAP,
) -> list[ChunkPiece]:
    """Split ``text`` located at ``base_offset`` in its section, mapping offsets."""
    pieces: list[ChunkPiece] = []
    for piece, piece_start, piece_end in split_with_offsets(
        splitter, text, token_counter, max_overlap_tokens
    ):
        start, end = map_range(line_maps, base_offset + piece_start, base_offset + piece_end)
        pieces.append((piece, start, end))
    return pieces
