"""Fetcher for Source A: devjoe_huntindex (https://devjoe.appspot.com/huntindex/)."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.cache import DEFAULT_CACHE_ROOT, RawCache

logger = logging.getLogger(__name__)

SOURCE_NAME = "devjoe_huntindex"
BASE_INDEX_URL = "https://devjoe.appspot.com/huntindex/index/"
PUZZLES_INDEX_URL = "https://devjoe.appspot.com/huntindex/index/puzzles.html"


def extract_puzzle_urls(puzzles_index_html: str) -> list[str]:
    """Extract ordered, deduplicated absolute puzzle URLs from index/puzzles.html."""
    soup = BeautifulSoup(puzzles_index_html, "lxml")
    urls: list[str] = []
    seen: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if "/puzzle/" not in href and not href.startswith("../puzzle/"):
            continue
        abs_url = urljoin(BASE_INDEX_URL, href)
        if abs_url not in seen:
            seen.add(abs_url)
            urls.append(abs_url)
    return urls


def fetch_devjoe(
    limit: Optional[int] = None,
    offset: int = 0,
    delay: float = 1.5,
    force_refresh: bool = False,
    cache_root: Path | str = DEFAULT_CACHE_ROOT,
) -> dict[str, int]:
    """Fetch devjoe_huntindex puzzles index and individual puzzle pages into raw cache."""
    cache = RawCache(
        source=SOURCE_NAME,
        cache_root=cache_root,
        delay=delay,
        force_refresh=force_refresh,
    )

    index_html, _, index_from_cache = cache.fetch_text(PUZZLES_INDEX_URL)
    logger.info(
        "Fetched puzzles index (%s)",
        "cache" if index_from_cache else "network",
    )

    puzzle_urls = extract_puzzle_urls(index_html)
    total_discovered = len(puzzle_urls)
    if offset > 0:
        puzzle_urls = puzzle_urls[offset:]
    if limit is not None:
        puzzle_urls = puzzle_urls[: max(0, limit)]

    fetched_network = 0
    fetched_cache = 0
    errors = 0

    for idx, url in enumerate(puzzle_urls, start=1):
        try:
            _, _, from_cache = cache.fetch(url)
            if from_cache:
                fetched_cache += 1
            else:
                fetched_network += 1
            logger.debug("[%d/%d] %s (%s)", idx, len(puzzle_urls), url, "cache" if from_cache else "network")
            if idx % 100 == 0 or idx == len(puzzle_urls):
                logger.info(
                    "Progress [%d/%d]: network=%d cache=%d errors=%d",
                    idx,
                    len(puzzle_urls),
                    fetched_network,
                    fetched_cache,
                    errors,
                )
        except Exception as exc:
            errors += 1
            logger.warning("[%d/%d] Failed to fetch %s: %s", idx, len(puzzle_urls), url, exc)

    return {
        "discovered": total_discovered,
        "selected": len(puzzle_urls),
        "network": fetched_network,
        "cache": fetched_cache,
        "errors": errors,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch devjoe_huntindex pages into raw cache.")
    parser.add_argument("--limit", type=int, default=None, help="Max number of puzzle pages to fetch.")
    parser.add_argument("--offset", type=int, default=0, help="Skip first N puzzles from index.")
    parser.add_argument("--delay", type=float, default=1.5, help="Delay in seconds between HTTP requests.")
    parser.add_argument("--force-refresh", action="store_true", help="Re-fetch URLs even if cached.")
    parser.add_argument("--cache-root", type=Path, default=DEFAULT_CACHE_ROOT, help="Raw cache root directory.")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging.")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    stats = fetch_devjoe(
        limit=args.limit,
        offset=args.offset,
        delay=args.delay,
        force_refresh=args.force_refresh,
        cache_root=args.cache_root,
    )
    logger.info("Done: %s", stats)


if __name__ == "__main__":
    main()
