"""Parser for cached devjoe_huntindex puzzle pages into parsed/puzzles.jsonl."""

from __future__ import annotations

import argparse
import json
import logging
import re
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from src.cache import DEFAULT_CACHE_ROOT
from src.models import CacheManifestEntry, PuzzleRecord, write_jsonl

logger = logging.getLogger(__name__)

SOURCE_NAME = "devjoe_huntindex"
DEFAULT_OUTPUT_PATH = Path("parsed/puzzles.jsonl")
_YEAR_RE = re.compile(r"(19\d{2}|20\d{2})")
_WHITESPACE_RE = re.compile(r"\s+")


def _normalize_term(raw: str) -> str:
    cleaned = _WHITESPACE_RE.sub(" ", raw).strip().lower()
    return cleaned.strip("“”\"'")


def _normalize_hunt_id(raw_hunt_slug: str, hunt_year: Optional[int]) -> str:
    if raw_hunt_slug.startswith("mit") and hunt_year is not None:
        return f"mitmh-{hunt_year}"
    return raw_hunt_slug


def _normalize_puzzle_id(raw_puzzle_slug: str, hunt_id: str, hunt_year: Optional[int]) -> str:
    if hunt_year is not None and raw_puzzle_slug.startswith(f"mit{hunt_year}"):
        suffix = raw_puzzle_slug[len(f"mit{hunt_year}") :]
        if suffix:
            return f"{hunt_id}-{suffix}"
    return raw_puzzle_slug


def parse_puzzle_html(html: str, page_url: str) -> Optional[PuzzleRecord]:
    """Parse a single devjoe /huntindex/puzzle/<slug> HTML page into a PuzzleRecord."""
    soup = BeautifulSoup(html, "lxml")

    h2 = soup.find("h2")
    if h2 is None:
        logger.warning("Skipping %s: missing <h2> puzzle title", page_url)
        return None
    puzzle_title = _WHITESPACE_RE.sub(" ", h2.get_text(" ", strip=True)).strip()

    hunt_anchor = soup.find("a", href=re.compile(r"/hunt/|^\.\./hunt/"))
    if hunt_anchor is not None:
        hunt_name = _WHITESPACE_RE.sub(" ", hunt_anchor.get_text(" ", strip=True)).strip()
        raw_hunt_slug = Path(urlparse(hunt_anchor["href"]).path).name
    else:
        hunt_name = "Unknown Hunt"
        raw_hunt_slug = "unknown"

    year_match = _YEAR_RE.search(hunt_name) or _YEAR_RE.search(raw_hunt_slug)
    hunt_year = int(year_match.group(1)) if year_match else None

    hunt_id = _normalize_hunt_id(raw_hunt_slug, hunt_year)
    raw_puzzle_slug = Path(urlparse(page_url).path).name
    puzzle_id = _normalize_puzzle_id(raw_puzzle_slug, hunt_id, hunt_year)

    source_url = page_url
    for anchor in soup.find_all("a", href=True):
        if anchor.get_text(strip=True).lower() == "puzzle page":
            source_url = anchor["href"].strip()
            break

    raw_tags: list[str] = []
    seen_tags: set[str] = set()
    for anchor in soup.find_all("a", href=re.compile(r"/keyword/|^\.\./keyword/")):
        tag = _WHITESPACE_RE.sub(" ", anchor.get_text(" ", strip=True)).strip()
        if tag and tag not in seen_tags:
            seen_tags.add(tag)
            raw_tags.append(tag)

    extracted_terms: list[str] = []
    seen_terms: set[str] = set()
    for tag in raw_tags:
        term = _normalize_term(tag)
        if term and term not in seen_terms:
            seen_terms.add(term)
            extracted_terms.append(term)

    return PuzzleRecord(
        source=SOURCE_NAME,
        hunt_id=hunt_id,
        hunt_name=hunt_name,
        hunt_year=hunt_year,
        puzzle_id=puzzle_id,
        puzzle_title=puzzle_title,
        source_url=source_url,
        raw_tags=raw_tags,
        extracted_terms=extracted_terms,
        summary_text="",
    )


def parse_devjoe_cache(
    cache_root: Path | str = DEFAULT_CACHE_ROOT,
    output_path: Path | str = DEFAULT_OUTPUT_PATH,
    limit: Optional[int] = None,
) -> int:
    """Parse all cached devjoe puzzle pages from manifest.jsonl into parsed/puzzles.jsonl."""
    manifest_path = Path(cache_root) / SOURCE_NAME / "manifest.jsonl"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")

    entries: list[CacheManifestEntry] = []
    with manifest_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            entry = CacheManifestEntry.from_dict(json.loads(line))
            if "/huntindex/puzzle/" in entry.url:
                entries.append(entry)

    if limit is not None:
        entries = entries[: max(0, limit)]

    records: list[PuzzleRecord] = []
    for entry in entries:
        raw_file = Path(entry.raw_path)
        if not raw_file.exists():
            logger.warning("Missing cached file %s for %s", raw_file, entry.url)
            continue
        html = raw_file.read_text(encoding="utf-8", errors="replace")
        record = parse_puzzle_html(html, entry.url)
        if record is not None:
            records.append(record)

    return write_jsonl(output_path, records)


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse cached devjoe_huntindex pages into JSONL.")
    parser.add_argument("--cache-root", type=Path, default=DEFAULT_CACHE_ROOT, help="Raw cache root directory.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH, help="Output JSONL path.")
    parser.add_argument("--limit", type=int, default=None, help="Max number of cached puzzle pages to parse.")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging.")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    count = parse_devjoe_cache(
        cache_root=args.cache_root,
        output_path=args.output,
        limit=args.limit,
    )
    logger.info("Wrote %d records to %s", count, args.output)


if __name__ == "__main__":
    main()
