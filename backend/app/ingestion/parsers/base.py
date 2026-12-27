"""Shared contracts for the ingestion parsers.

Output contract for every parsed document (``Document.metadata``):

- ``source``: original local path or URL exactly as supplied by the caller.
- ``file_name``: file name (or the last URL path segment).
- ``file_type``: one of :data:`FileType` values, detected from the real input.
- ``title``: best-effort title (first ``#`` heading, else the first heading,
  else the HTML ``<title>`` for HTML sources), or ``None`` when unavailable.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Protocol, Self, TypedDict

from langchain_core.documents import Document
from pydantic import BaseModel, model_validator

from app.core.helpers import FileType


class SourceInput(BaseModel):
    """A single ingestion input: either a local file path or an HTTP(S) URL."""

    kind: Literal["file", "url"]
    path: Path | None = None
    url: str | None = None

    @model_validator(mode="after")
    def _check_shape(self) -> Self:
        if self.kind == "file":
            valid = self.path is not None and self.url is None
            message = "kind='file' requires exactly one 'path' and no 'url'"
        else:
            valid = bool(self.url) and self.path is None
            message = "kind='url' requires exactly one 'url' and no 'path'"
        if not valid:
            raise ValueError(message)
        return self

    @classmethod
    def from_path(cls, path: str | Path) -> Self:
        return cls(kind="file", path=Path(path))

    @classmethod
    def from_url(cls, url: str) -> Self:
        return cls(kind="url", url=url)


class DocumentMetadata(TypedDict):
    """Typed view of the metadata contract (values stored in Document.metadata)."""

    source: str
    file_name: str
    file_type: FileType
    title: str | None


class Parser(Protocol):
    """A parser turns a local file into raw markdown documents."""

    def parse(self, path: Path) -> list[Document]: ...
