# Implementation Plan: `dingword-corpus`

## Constraints & Conventions
- **Language:** Python 3.10+ (standard library + `requests`, `beautifulsoup4`, `lxml` — keep dependencies minimal in `requirements.txt`).
- **Polite Scraping:** Respect `robots.txt`, identify with a clear `User-Agent`, enforce a configurable delay (`--delay`, default `1.5s`) between requests, and **never re-fetch a URL already present in `cache/raw/` unless `--force-refresh` is passed**.
- **Separation of Concerns:** Keep network fetching (`src/fetch_*.py`), HTML parsing (`src/parse_*.py`), normalization/taxonomy mapping (`src/build_corpus.py`), manual overrides (`config/taxonomy.json`, `config/puzzle_tag_overrides.json`), and the curation UI (`src/review_ui.py`) in separate modules.

---

## Phase 1: Skeleton, Cache Layer & Single-Source Smoke Test
1. Create `requirements.txt` and Python package layout under `src/`:
   - `src/cache.py`: URL hashing, polite HTTP GET with retry/backoff, disk caching under `cache/raw/<source>/`, and `manifest.jsonl` logging.
   - `src/models.py`: Dataclasses / validation helpers matching `docs/SCHEMA.md`.
2. Implement **Source A (`devjoe_huntindex`)** fetcher + parser:
   - Fetch the index pages (supporting `--limit N` for fast smoke testing).
   - Parse into `parsed/puzzles.jsonl` (capturing hunt year/name, puzzle title, structured keywords/tags, and URLs).
3. Run a smoke test (`--limit 5`) and inspect sample records in `parsed/puzzles.jsonl` before proceeding.

## Phase 2: Additional Sources (`puzzlehuntcalendar` & Hunt Directories)
1. Implement **Source B (`puzzlehuntcalendar`)** fetcher + parser:
   - Fetch current and archived calendar listing pages into `cache/raw/puzzlehuntcalendar/`.
   - Extract event titles, dates, links, and blurb text into `parsed/events.jsonl`.
2. Implement **Source C (Non-MIT Online Hunt Archives — release-time puzzle inspection)**:
   - Fetch **puzzle pages only** (not solutions, since dingwords must reflect what is observable on puzzle release rather than hidden post-solve twists).
   - Have an AI pass write a short release-time `summary_text` and candidate `extracted_terms` from visible puzzle content, vetted via `/pilot` (`parsed/pilot_nonmit.jsonl`) before integrating into `parsed/puzzles.jsonl`.

## Phase 3: Normalization, Taxonomy Mapping & Weighting (`src/build_corpus.py`)
1. Normalize candidate terms (case normalization, whitespace cleanup, conservative singular/plural folding, outer-quote stripping).
2. Load editable rules from `config/taxonomy.json` and `config/puzzle_tag_overrides.json`:
   - `alias_groups` & `scoped_aliases`: Map variants/aliases to canonical `term` globally or per `path`.
   - `keyword_to_path`: Maps canonical terms to a single `path` array or multiple `path` arrays (defaulting unmatched terms to `["Uncategorized"]`).
   - Exclusion buckets (`structural_noise`, `baseline_primitives`, `unobservable_at_release`, `non_interest_attributes`, `blocklist`): See [docs/TAXONOMY.md](TAXONOMY.md).
3. Emit every category/subcategory prefix as a dingword and roll up distinct descendant `puzzle_hunt_count`, `puzzle_hunt_pct`, `puzzle_count`, and `calendar_event_count`.
4. Emit `output/dingwords.json` plus a human-readable `output/review_candidates.csv` sorted by frequency, and curate via the local Review UI (`python3 -m src.review_ui`).