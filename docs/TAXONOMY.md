# Dingword Taxonomy & Exclusion Rules (`config/taxonomy.json`)

`dingword-corpus` builds a curated list of **dingwords**—topic, mechanic, and domain-expertise tags used to notify interested teammates when a newly released puzzle's short summary mentions them.

When a puzzle is released, a teammate spends a few minutes inspecting it and writing a brief summary answering *"What is this puzzle about?"* Any dingwords in that summary trigger notifications to teammates who signed up for them.

Because of that workflow, terms in [config/taxonomy.json](file:///home/whuang/projects/dingword-corpus/config/taxonomy.json) are split into **included dingwords** (mapped via `keyword_to_path`, `alias_groups`, and `scoped_aliases`) and **four special-case exclusion buckets** (plus an ad-hoc `blocklist`):

---

## Exclusion Buckets

### 1. `structural_noise`
**Definition:** Terms describing *how a puzzle sits in the hunt* or hunt-wide logistics, rather than puzzle content someone would list as an interest or expertise.

- **Examples:** `metapuzzle`, `answer given for completing task`, `tangible objects given to teams`, `events`, `intermediate tasks`, `mystery hunt: refers to other puzzle in same hunt`.
- **Rule of thumb:** *"Is this about hunt structure/admin rather than what the puzzle is about?"*

### 2. `baseline_primitives`
**Definition:** Ubiquitous puzzle-hunt encodings, ciphers, and wordplay staples that are so common almost every experienced hunter is expected to recognize them without needing a specialist ping.

- **Examples:** `Morse code`, `Braille`, `semaphore`, `A=1, B=2, ...`, `Caesar shifts`, `anagrams`, `overlays`, `deletions and insertions`, `trivia`, `homophones`, `wordplay (other)`.
- **Rule of thumb:** *"Would pinging everyone who knows this fire on half the hunt?"*

### 3. `unobservable_at_release`
**Definition:** Attributes that **cannot reliably be observed when a puzzle is first released**—they only become apparent mid-solve, post-solve, or in hindsight, so a 3-minute release summary writer won't mention them.

- **Examples:** `discover the hidden rules`, `TETCBN (answer appears as part of puzzle)`, `tetcban`, `tetcbin`, `tetcbt`, `extra answers`, `backsolving`, `multiple answers to logic puzzles`, `solution missing`, `fake answer callback`, `hidden puzzle`, `meta solving`.
- **Rule of thumb:** *"Could someone tell this is true in the first 3 minutes of looking at the puzzle before solving it?"*

### 4. `non_interest_attributes`
**Definition:** Properties of puzzles that aren't hunt structure or universal solving staples, and may even be visible at release, yet **nobody would list them as a personal interest or expertise** to get notified on.

- **Examples:** `puzzles written by solving teams`, `randomized elements`, `procedurally generated puzzles`, `unmanageably many/huge puzzles`, `impossible puzzles`, `free puzzle`, `same title, different work`.
- **Rule of thumb:** *"Would anyone on the team realistically sign up to get pinged whenever a puzzle has this property?"*

*(An optional `blocklist` array is also supported for any ad-hoc noise terms.)*

---

## Inclusion & Mapping Rules

- **`keyword_to_path`**: Maps a normalized canonical term to a category path array (e.g., `["Arts & Pop Culture", "Music"]`), or a list of path arrays for multi-category terms (e.g., `"cats": [["STEM", "Biology"], ["Arts & Pop Culture", "Video"]]`). Unmatched terms default to `["Uncategorized"]`.
- **`alias_groups`**: Maps `{ "Canonical Display Name": ["variant 1", "variant 2"] }` globally across the corpus, merging counts and attaching `aliases` in [output/dingwords.json](file:///home/whuang/projects/dingword-corpus/output/dingwords.json).
- **`scoped_aliases`**: Maps `{ "Term": { "Category > Subcategory": ["alias 1", ...] } }` so a multi-path term can have distinct aliases and puzzle counts per path (e.g., `"feline"` → `Cats` in `STEM > Biology`, `"Cats (movie)"` → `Cats` in `Arts & Pop Culture > Video`). A scoped alias only intercepts raw DevJoe tags that are not already exact `keyword_to_path` keys (so e.g. `"bridges"` stays a Geography dingword while also appearing in `hashiwokakero`'s `aliases`).
- **Category Dingwords & Count Rollup**: Every category and subcategory prefix in `keyword_to_path` is also emitted as a dingword in [output/dingwords.json](file:///home/whuang/projects/dingword-corpus/output/dingwords.json), with `stats` computed as the distinct union of puzzles/hunts/events across itself and all descendant dingwords.
- **`config/puzzle_tag_overrides.json`**: Per-puzzle `remove`/`add` tag overrides applied during `build_corpus()` without modifying `parsed/puzzles.jsonl` (used for splitting conflated DevJoe tags like `runarounds (and photo identification of MIT)` or `bridges`).
- **Review UI (`python3 -m src.review_ui`)**: Local web UI at `http://127.0.0.1:8765` for curating `config/taxonomy.json` (`/`), inspecting puzzle/solution links, and vetting non-MIT puzzle-only AI descriptions (`/pilot`).
