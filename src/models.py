"""Dataclasses and JSONL helpers matching docs/SCHEMA.md."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, TypeVar

SCHEMA_VERSION = 1

T = TypeVar("T")


@dataclass
class CacheManifestEntry:
    """Stage 1: Raw cache manifest record."""

    url_hash: str
    source: str
    url: str
    fetched_at: str
    http_status: int
    content_type: str
    raw_path: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CacheManifestEntry:
        return cls(
            url_hash=str(data["url_hash"]),
            source=str(data["source"]),
            url=str(data["url"]),
            fetched_at=str(data["fetched_at"]),
            http_status=int(data["http_status"]),
            content_type=str(data.get("content_type", "")),
            raw_path=str(data["raw_path"]),
        )


@dataclass
class PuzzleRecord:
    """Stage 2A: Parsed puzzle-level record (parsed/puzzles.jsonl)."""

    source: str
    hunt_id: str
    hunt_name: str
    hunt_year: int | None
    puzzle_id: str
    puzzle_title: str
    source_url: str
    raw_tags: list[str] = field(default_factory=list)
    extracted_terms: list[str] = field(default_factory=list)
    summary_text: str = ""
    schema_version: int = SCHEMA_VERSION

    def validate(self) -> None:
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(f"Unsupported schema_version: {self.schema_version}")
        for required in ("source", "hunt_id", "hunt_name", "puzzle_id", "puzzle_title", "source_url"):
            if not getattr(self, required):
                raise ValueError(f"PuzzleRecord missing required field: {required}")
        if self.hunt_year is not None and not isinstance(self.hunt_year, int):
            raise ValueError(f"hunt_year must be int or None, got {type(self.hunt_year)}")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "schema_version": self.schema_version,
            "source": self.source,
            "hunt_id": self.hunt_id,
            "hunt_name": self.hunt_name,
            "hunt_year": self.hunt_year,
            "puzzle_id": self.puzzle_id,
            "puzzle_title": self.puzzle_title,
            "source_url": self.source_url,
            "raw_tags": list(self.raw_tags),
            "extracted_terms": list(self.extracted_terms),
            "summary_text": self.summary_text,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PuzzleRecord:
        return cls(
            schema_version=int(data.get("schema_version", SCHEMA_VERSION)),
            source=str(data["source"]),
            hunt_id=str(data["hunt_id"]),
            hunt_name=str(data["hunt_name"]),
            hunt_year=int(data["hunt_year"]) if data.get("hunt_year") is not None else None,
            puzzle_id=str(data["puzzle_id"]),
            puzzle_title=str(data["puzzle_title"]),
            source_url=str(data["source_url"]),
            raw_tags=[str(t) for t in data.get("raw_tags", [])],
            extracted_terms=[str(t) for t in data.get("extracted_terms", [])],
            summary_text=str(data.get("summary_text", "")),
        )


@dataclass
class EventRecord:
    """Stage 2B: Parsed hunt/event-level record (parsed/events.jsonl)."""

    source: str
    event_id: str
    event_name: str
    event_date: str
    source_url: str
    description_text: str = ""
    extracted_terms: list[str] = field(default_factory=list)
    schema_version: int = SCHEMA_VERSION

    def validate(self) -> None:
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(f"Unsupported schema_version: {self.schema_version}")
        for required in ("source", "event_id", "event_name", "source_url"):
            if not getattr(self, required):
                raise ValueError(f"EventRecord missing required field: {required}")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "schema_version": self.schema_version,
            "source": self.source,
            "event_id": self.event_id,
            "event_name": self.event_name,
            "event_date": self.event_date,
            "source_url": self.source_url,
            "description_text": self.description_text,
            "extracted_terms": list(self.extracted_terms),
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)


def write_jsonl(path: Path | str, records: Iterable[Any]) -> int:
    """Write records (supporting `.to_json()`) to a JSONL file, returning count written."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with out_path.open("w", encoding="utf-8") as fh:
        for record in records:
            fh.write(record.to_json() + "\n")
            count += 1
    return count
