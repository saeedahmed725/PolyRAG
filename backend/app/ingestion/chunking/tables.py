"""Pipe-table splitting inside an oversized section.

Implements the table rules measured in
``evaluation/reports/chunking_structure_validation_report.md`` (S4/S5):

- a table that fits in ``config.chunk_size`` tokens is one atomic chunk;
- a larger table is split by data rows, repeating the header + separator lines
  in every chunk;
- a single row that does not fit with the header is split with the recursive
  splitter at ``config.chunk_size - header`` tokens (header repeated); if the
  header alone leaves less than ``_MIN_ROW_BUDGET`` tokens for rows, the whole
  table block falls back to the recursive splitter.

For row-split chunks the returned offsets point at the data rows; the repeated
header is synthetic context.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Final

from app.ingestion.chunking.blocks import Block
from app.ingestion.chunking.offsets import (
    ChunkPiece,
    LineMap,
    iter_lines,
    map_range,
    split_and_map,
)
from app.ingestion.chunking.tokens import (
    DEFAULT_CHUNKING_CONFIG,
    ChunkingConfig,
    TokenCounter,
    make_size_splitter,
)

_TABLE_SEPARATOR_CELL_RE: Final[re.Pattern[str]] = re.compile(r"^\s*:?-{3,}:?\s*$")
# A header leaving less room than this for a row is treated like an oversized
# header: the whole table block falls back to the recursive splitter.
_MIN_ROW_BUDGET: Final[int] = 16


def _is_table_separator(line: str) -> bool:
    """Return True when ``line`` is a Markdown pipe-table separator row."""
    stripped = line.strip()
    if "|" not in stripped:
        return False
    cells = stripped.strip("|").split("|")
    return bool(cells) and all(_TABLE_SEPARATOR_CELL_RE.match(cell) for cell in cells)


def _clean_table_text(raw: str) -> str:
    """Remove trailing whitespace that LangChain leaves on aggregated lines."""
    return "\n".join(line.rstrip() for line in raw.split("\n"))


def _row_text(header_text: str, rows: Sequence[str]) -> str:
    return f"{header_text}\n" + "\n".join(rows)


def _split_oversized_row(
    header_text: str,
    row: str,
    budget: int,
    row_section_start: int,
    line_maps: Sequence[LineMap],
    token_counter: TokenCounter,
    config: ChunkingConfig,
) -> list[ChunkPiece]:
    """Split one row that does not fit with the header, repeating the header.

    The row is split with the recursive splitter using ``chunk_size - header``
    tokens. If a tokenization shift at the boundaries makes a chunk exceed the
    ceiling, the budget is reduced and the row is re-split. If the budget runs
    out, the row is split without the header as a last resort.
    """
    chunk_size = config.chunk_size
    while budget >= 1:
        overlap = min(config.chunk_overlap, max(0, budget // 6))
        splitter = make_size_splitter(token_counter, budget, overlap)
        pieces = split_and_map(row, row_section_start, line_maps, splitter, token_counter, overlap)
        built = [(f"{header_text}\n{piece}", start, end) for piece, start, end in pieces]
        excess = max((token_counter(text) - chunk_size for text, _s, _e in built), default=0)
        if excess <= 0:
            return built
        budget -= max(1, excess)
    return split_and_map(
        row,
        row_section_start,
        line_maps,
        make_size_splitter(token_counter, chunk_size, config.chunk_overlap),
        token_counter,
        config.chunk_overlap,
    )


def split_table_block(
    section_text: str,
    block: Block,
    line_maps: Sequence[LineMap],
    token_counter: TokenCounter,
    config: ChunkingConfig = DEFAULT_CHUNKING_CONFIG,
) -> list[ChunkPiece]:
    """Split one table block: atomic if it fits, else by rows with a header."""
    chunk_size = config.chunk_size
    raw_block = section_text[block.start : block.end]
    table_text = _clean_table_text(raw_block)
    if token_counter(table_text) <= chunk_size:
        start, end = map_range(line_maps, block.start, block.end)
        return [(table_text, start, end)]

    raw_lines = list(iter_lines(raw_block))
    lines = [raw.rstrip() for _start, _end, raw in raw_lines]
    header_line_count = 2 if len(lines) >= 2 and _is_table_separator(lines[1]) else 1
    header_text = "\n".join(lines[:header_line_count])
    available = chunk_size - token_counter(f"{header_text}\n")
    if available < _MIN_ROW_BUDGET:
        return split_and_map(
            raw_block,
            block.start,
            line_maps,
            make_size_splitter(token_counter, chunk_size, config.chunk_overlap),
            token_counter,
            config.chunk_overlap,
        )

    rows = lines[header_line_count:]
    body_lines = raw_lines[header_line_count:]

    def row_range(row_index: int) -> tuple[int, int]:
        row_start, row_end, _raw = body_lines[row_index]
        return map_range(line_maps, block.start + row_start, block.start + row_end)

    result: list[ChunkPiece] = []
    current: list[str] = []
    current_first = 0

    def flush(last_row: int) -> None:
        nonlocal current
        if not current:
            return
        start = row_range(current_first)[0]
        _unused, end = row_range(last_row)
        result.append((_row_text(header_text, current), start, end))
        current = []

    for index, row in enumerate(rows):
        if token_counter(_row_text(header_text, [*current, row])) <= chunk_size:
            if not current:
                current_first = index
            current.append(row)
            continue
        if current:
            flush(index - 1)
        if token_counter(_row_text(header_text, [row])) <= chunk_size:
            current = [row]
            current_first = index
            continue
        row_start, _row_end, _raw = body_lines[index]
        result.extend(
            _split_oversized_row(
                header_text,
                row,
                available,
                block.start + row_start,
                line_maps,
                token_counter,
                config,
            )
        )
    flush(len(rows) - 1)
    return result
