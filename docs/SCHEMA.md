# Dingword Corpus Schemas (v0.1)

*(See [docs/TAXONOMY.md](TAXONOMY.md) for definitions of `structural_noise`, `baseline_primitives`, `unobservable_at_release`, `non_interest_attributes`, `blocklist`, and taxonomy mapping rules.)*

## Design Principles
1. **Cache Once, Parse Often:** Raw HTTP responses are stored verbatim on disk alongside fetch metadata. Changing extraction or taxonomy rules never requires re-fetching remote URLs.
2. **Source Separation:** Puzzle-level corpora (e.g., MIT Mystery Hunt / DevJoe index) and event/hunt-level corpora (e.g., w`puzzlehuntcalendar.com`) are parsed into distinct intermediate structures before weighting.
3. **Flat Output + Dynamic Tree:** The final `dingwords.json` is a flat list of nodes with `path` arrays so the picker UI can dynamically filter by frequency or collapse small subcategories.

---

## Stage 1: Raw Cache Manifest (`cache/raw/<source>/manifest.jsonl`)
One JSON object per fetched URL (append-only or keyed by `url_hash`):

```json
{
  "url_hash": "a1b2c3d4e5f6",
  "source": "devjoe_huntindex",
  "url": "[https://devjoe.appspot.com/huntindex/](https://devjoe.appspot.com/huntindex/)...",
  "fetched_at": "2026-11-24T06:30:00Z",
  "http_status": 200,
  "content_type": "text/html; charset=utf-8",
  "raw_path": "cache/raw/devjoe_huntindex/a1b2c3d4e5f6.html"
}
```

---

## Stage 2A: Parsed Puzzle-Level Records (`parsed/puzzles.jsonl`)
Extracted from puzzle-level archives/indices (one record per puzzle):

```json
{
  "schema_version": 1,
  "source": "devjoe_huntindex",
  "hunt_id": "mitmh-2024",
  "hunt_name": "MIT Mystery Hunt 2024",
  "hunt_year": 2024,
  "puzzle_id": "mitmh-2024-example",
  "puzzle_title": "Example Puzzle Title",
  "source_url": "https://...",
  "raw_tags": ["Cryptic", "Crossword", "Anime"],
  "extracted_terms": ["cryptic crossword", "anime"],
  "summary_text": ""
}
```

## Stage 2B: Parsed Hunt/Event-Level Records (`parsed/events.jsonl`)
Extracted from hunt calendars and directories (one record per listed hunt/event):

```json
{
  "schema_version": 1,
  "source": "puzzlehuntcalendar",
  "event_id": "phc-2025-04-example",
  "event_name": "Example Puzzle Hunt",
  "event_date": "2025-04-12",
  "source_url": "https://...",
  "description_text": "A weekend puzzle hunt themed around classic JRPGs and logic grids.",
  "extracted_terms": ["jrpg", "logic grids"]
}
```

---

## Stage 3: Final Picker Output (`output/dingwords.json`)
Consumed directly by the standalone `dingword-picker` web app:

- **Category nodes:** Every category and subcategory prefix in `keyword_to_path` is also emitted as a dingword node (with `path` equal to that prefix) whose `stats` are the distinct union of puzzles, hunts, and events across itself and all descendant dingwords.
- **Multi-path terms:** A term mapped to multiple paths (e.g., `cats`, `Clue`, `Wheel of Fortune`) is emitted as one node per `(term, path)` with deduplicated `id`s (`cats`, `cats-2`), per-path `aliases` (via `scoped_aliases`), and independent `stats`.

```json
{
  "schema_version": 1,
  "generated_at": "2026-11-24T07:00:00Z",
  "corpus_summary": {
    "total_puzzle_hunts": 45,
    "total_puzzles": 4800,
    "total_calendar_events": 320
  },
  "dingwords": [
    {
      "id": "one-piece",
      "term": "One Piece",
      "path": ["Pop Culture & Media", "Anime & Manga"],
      "aliases": ["Luffy", "Straw Hat"],
      "stats": {
        "puzzle_hunt_count": 11,
        "total_puzzle_hunts": 45,
        "puzzle_hunt_pct": 0.244,
        "puzzle_count": 15,
        "calendar_event_count": 2
      },
      "is_custom": false
    }
  ]
}
```