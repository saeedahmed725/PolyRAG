"""Error hierarchy for the chunking layer.

Chunking failures are internal invariant violations (for example, a section line
that cannot be mapped back to the cleaned document), but they still carry a
stable machine-readable ``code`` like the rest of the ingestion errors.
"""

from __future__ import annotations

from app.ingestion.parsers.errors import IngestionError


class ChunkingError(IngestionError):
    """The chunker could not split or map a cleaned document safely."""

    code = "chunking_error"


class MappingError(ChunkingError):
    """A section line or chunk could not be mapped to absolute source offsets."""

    code = "chunk_mapping_error"
