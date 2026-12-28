"""Fetch cached MIT Mystery Hunt solution/puzzle pages for movies and TV shows puzzles."""

from __future__ import annotations

import logging
from src.cache import RawCache
from src.review_ui import _get_examples_for_term

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
    by_id = {}
    for term in ("movies", "tv shows"):
        for ex in _get_examples_for_term(term):
            by_id[ex["puzzle_id"]] = ex

    examples = sorted(by_id.values(), key=lambda x: (-x["hunt_year"], x["puzzle_id"]))
    cache = RawCache(source="mit_puzzles", delay=1.5)

    net = 0
    cached = 0
    errors = 0
    for idx, ex in enumerate(examples, start=1):
        url = ex["solution_url"] or ex["source_url"]
        if not url:
            continue
        try:
            _, _, from_cache = cache.fetch(url)
            if from_cache:
                cached += 1
            else:
                net += 1
        except Exception as exc:
            errors += 1
            logger.warning("[%d/%d] Error fetching %s: %s", idx, len(examples), url, exc)
            if ex["solution_url"] and ex["source_url"] and ex["source_url"] != url:
                try:
                    _, _, from_cache = cache.fetch(ex["source_url"])
                    if from_cache:
                        cached += 1
                    else:
                        net += 1
                except Exception as exc2:
                    logger.warning("[%d/%d] Fallback error %s: %s", idx, len(examples), ex["source_url"], exc2)

        if idx % 25 == 0 or idx == len(examples):
            logger.info("Progress [%d/%d]: network=%d cache=%d errors=%d", idx, len(examples), net, cached, errors)


if __name__ == "__main__":
    main()
