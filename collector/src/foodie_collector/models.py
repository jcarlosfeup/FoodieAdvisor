"""Plain data types passed between sources and loaders."""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Rejection:
    """A source record that could not be landed in the raw layer."""

    source_record_id: str | None
    reason: str
    payload: dict[str, Any] | None = None


@dataclass
class ParseResult:
    records: list[dict[str, Any]] = field(default_factory=list)
    rejections: list[Rejection] = field(default_factory=list)
