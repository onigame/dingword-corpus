"""Fetch cached MIT Mystery Hunt solution/puzzle pages for runaround classification."""

from __future__ import annotations

import logging
from src.cache import RawCache
from src.review_ui import _get_examples_for_term

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
    examples = _get_examples_for_term("runarounds (and photo identification of mit)")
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
            # Fallback to source_url if solution_url failed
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
