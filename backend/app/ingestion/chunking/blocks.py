"""Segment one long section into prose and pipe-table blocks.

A table is a run of at least two consecutive lines starting with ``|`` outside
fenced code blocks (validated in S5d). A single ``|`` line and anything inside
fences stay prose. Block offsets are character ranges in the section text.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.core.helpers import FenceTracker
from app.ingestion.chunking.offsets import Line, iter_lines


@dataclass(frozen=True)
class Block:
    """A prose or table range inside one section's re-formatted text."""

    kind: Literal["prose", "table"]
    start: int
    end: int


def _table_line_flags(lines: list[Line]) -> list[bool]:
    """Flag lines starting with ``|`` outside (and including no) fences."""
    flags: list[bool] = []
    fence = FenceTracker()
    for _start, _end, raw in lines:
        fence.feed(raw)
        flags.append((not fence.in_fence) and raw.strip().startswith("|"))
    return flags


def segment_blocks(section_text: str) -> list[Block]:
    """Split a section into prose and table blocks in source order."""
    lines = list(iter_lines(section_text))
    flags = _table_line_flags(lines)
    blocks: list[Block] = []
    prose_start: int | None = None

    def close_prose(end_index: int) -> None:
        nonlocal prose_start
        if prose_start is not None and prose_start < end_index:
            blocks.append(Block("prose", lines[prose_start][0], lines[end_index - 1][1]))
        prose_start = None

    index = 0
    while index < len(lines):
        if flags[index]:
            run_end = index
            while run_end < len(lines) and flags[run_end]:
                run_end += 1
            if run_end - index >= 2:
                close_prose(index)
                blocks.append(Block("table", lines[index][0], lines[run_end - 1][1]))
                index = run_end
                continue
        if prose_start is None:
            prose_start = index
        index += 1
    close_prose(len(lines))
    return [block for block in blocks if section_text[block.start : block.end].strip()]
