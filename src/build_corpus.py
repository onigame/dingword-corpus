"""Phase 3: Normalize, map taxonomy, weight, and emit output/dingwords.json + output/review_candidates.csv."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.models import SCHEMA_VERSION

logger = logging.getLogger(__name__)

DEFAULT_PUZZLES_PATH = Path("parsed/puzzles.jsonl")
DEFAULT_EVENTS_PATH = Path("parsed/events.jsonl")
DEFAULT_TAXONOMY_PATH = Path("config/taxonomy.json")
DEFAULT_OVERRIDES_PATH = Path("config/puzzle_tag_overrides.json")
DEFAULT_DINGWORDS_PATH = Path("output/dingwords.json")
DEFAULT_REVIEW_CSV_PATH = Path("output/review_candidates.csv")

_WHITESPACE_RE = re.compile(r"\s+")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def normalize_term(raw: str) -> str:
    """Normalize a candidate term for matching/deduplication."""
    cleaned = _WHITESPACE_RE.sub(" ", raw).strip().lower()
    return cleaned.strip("“”\"'")


def slugify(term: str) -> str:
    """Convert a canonical term into a URL-safe kebab-case ID."""
    slug = _SLUG_RE.sub("-", term.lower()).strip("-")
    return slug or "term"


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def load_taxonomy(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)

    structural_noise = {normalize_term(t) for t in data.get("structural_noise", []) if normalize_term(t)}
    baseline_primitives = {normalize_term(t) for t in data.get("baseline_primitives", []) if normalize_term(t)}
    unobservable_at_release = {
        normalize_term(t) for t in data.get("unobservable_at_release", []) if normalize_term(t)
    }
    non_interest_attributes = {
        normalize_term(t) for t in data.get("non_interest_attributes", []) if normalize_term(t)
    }
    blocklist = {normalize_term(t) for t in data.get("blocklist", []) if normalize_term(t)}

    # Support both {canonical: [aliases...]} and {alias: canonical}
    alias_to_canonical: dict[str, str] = {}
    canonical_aliases: dict[str, list[str]] = defaultdict(list)
    for key, val in data.get("alias_groups", {}).items():
        if isinstance(val, list):
            canonical_display = str(key).strip()
            canonical_norm = normalize_term(canonical_display)
            alias_to_canonical[canonical_norm] = canonical_display
            for alias in val:
                alias_str = str(alias).strip()
                alias_norm = normalize_term(alias_str)
                if alias_norm:
                    alias_to_canonical[alias_norm] = canonical_display
                    if alias_str not in canonical_aliases[canonical_norm]:
                        canonical_aliases[canonical_norm].append(alias_str)
        elif isinstance(val, str):
            alias_str = str(key).strip()
            canonical_display = val.strip()
            alias_norm = normalize_term(alias_str)
            canonical_norm = normalize_term(canonical_display)
            if alias_norm and canonical_norm:
                alias_to_canonical[alias_norm] = canonical_display
                if alias_str not in canonical_aliases[canonical_norm]:
                    canonical_aliases[canonical_norm].append(alias_str)

    # Support both single path ["A", "B"] and multi-path [["A", "B"], ["C", "D"]]
    raw_paths = dict(data.get("keyword_to_path", {}))
    raw_paths.update(data.get("category_rules", {}))
    keyword_to_paths: dict[str, list[list[str]]] = {}
    for kw, path_val in raw_paths.items():
        norm_kw = normalize_term(str(kw))
        if not norm_kw or not isinstance(path_val, list) or not path_val:
            continue
        if isinstance(path_val[0], list):
            paths_list = [[str(s) for s in p] for p in path_val if isinstance(p, list) and p]
        else:
            paths_list = [[str(p) for p in path_val]]
        if paths_list:
            keyword_to_paths[norm_kw] = paths_list

    # Scoped per-path aliases: {term: {"A > B": ["alias1", ...]}}
    scoped_aliases: dict[tuple[str, tuple[str, ...]], list[str]] = defaultdict(list)
    scoped_alias_lookup: dict[str, list[tuple[str, tuple[str, ...]]]] = defaultdict(list)
    scoped_term_displays: dict[str, str] = {}
    for term_key, path_map in data.get("scoped_aliases", {}).items():
        term_display_key = str(term_key).strip()
        canon_norm = normalize_term(term_display_key)
        if not canon_norm or not isinstance(path_map, dict):
            continue
        scoped_term_displays[canon_norm] = term_display_key
        for path_str, alias_list in path_map.items():
            path_tuple = tuple(s.strip() for s in str(path_str).split(">") if s.strip())
            if not path_tuple or not isinstance(alias_list, list):
                continue
            for alias in alias_list:
                alias_str = str(alias).strip()
                alias_norm = normalize_term(alias_str)
                if alias_str and alias_norm:
                    if alias_str not in scoped_aliases[(canon_norm, path_tuple)]:
                        scoped_aliases[(canon_norm, path_tuple)].append(alias_str)
                    scoped_alias_lookup[alias_norm].append((canon_norm, path_tuple))

    return {
        "structural_noise": structural_noise,
        "baseline_primitives": baseline_primitives,
        "unobservable_at_release": unobservable_at_release,
        "non_interest_attributes": non_interest_attributes,
        "blocklist": blocklist,
        "alias_to_canonical": alias_to_canonical,
        "canonical_aliases": canonical_aliases,
        "keyword_to_paths": keyword_to_paths,
        "scoped_aliases": scoped_aliases,
        "scoped_alias_lookup": scoped_alias_lookup,
        "scoped_term_displays": scoped_term_displays,
    }


def load_puzzle_overrides(path: Path) -> dict[str, dict[str, list[str]]]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data if isinstance(data, dict) else {}


def build_corpus(
    puzzles_path: Path = DEFAULT_PUZZLES_PATH,
    events_path: Path = DEFAULT_EVENTS_PATH,
    taxonomy_path: Path = DEFAULT_TAXONOMY_PATH,
    dingwords_path: Path = DEFAULT_DINGWORDS_PATH,
    review_csv_path: Path = DEFAULT_REVIEW_CSV_PATH,
    overrides_path: Path = DEFAULT_OVERRIDES_PATH,
    min_puzzles: int = 1,
    min_hunts: int = 1,
) -> dict[str, Any]:
    """Build output/dingwords.json and output/review_candidates.csv from parsed corpora."""
    puzzles = load_jsonl(puzzles_path)
    events = load_jsonl(events_path)
    taxonomy = load_taxonomy(taxonomy_path)
    overrides = load_puzzle_overrides(overrides_path)

    for p in puzzles:
        pid = str(p.get("puzzle_id", ""))
        ov = overrides.get(pid)
        if not ov:
            continue
        remove_norms = {normalize_term(t) for t in ov.get("remove", []) if normalize_term(t)}
        base_terms = list(p.get("raw_tags") or p.get("extracted_terms") or [])
        filtered = [t for t in base_terms if normalize_term(str(t)) not in remove_norms]
        for add_t in ov.get("add", []):
            if add_t not in filtered:
                filtered.append(add_t)
        p["raw_tags"] = filtered

    all_hunt_ids = {p["hunt_id"] for p in puzzles if p.get("hunt_id")}
    total_puzzle_hunts = len(all_hunt_ids)
    total_puzzles = len(puzzles)
    total_calendar_events = len(events)

    # First pass: collect normalized term occurrences to allow safe singular/plural folding
    raw_norm_counts: Counter[str] = Counter()
    for p in puzzles:
        terms = p.get("raw_tags") or p.get("extracted_terms") or []
        for t in terms:
            norm = normalize_term(str(t))
            if norm:
                raw_norm_counts[norm] += 1

    def resolve_canonical(raw_term: str) -> tuple[str, str]:
        """Return (canonical_norm, preferred_display_hint)."""
        norm = normalize_term(raw_term)
        if not norm:
            return "", ""

        # Explicit alias_groups take precedence
        if norm in taxonomy["alias_to_canonical"]:
            display = taxonomy["alias_to_canonical"][norm]
            return normalize_term(display), display

        # Conservative plural folding: only fold `<word>s` -> `<word>` if `<word>` exists in corpus
        if (
            len(norm) > 3
            and norm.endswith("s")
            and not norm.endswith(("ss", "us", "is", "ics"))
            and norm[:-1] in raw_norm_counts
        ):
            singular = norm[:-1]
            if singular in taxonomy["alias_to_canonical"]:
                display = taxonomy["alias_to_canonical"][singular]
                return normalize_term(display), display
            return singular, raw_term.strip()[:-1] if raw_term.strip().lower().endswith("s") else raw_term.strip()

        return norm, raw_term.strip()

    # Aggregate stats per (canonical_norm, path_tuple)
    hunt_sets: dict[tuple[str, tuple[str, ...]], set[str]] = defaultdict(set)
    puzzle_sets: dict[tuple[str, tuple[str, ...]], set[str]] = defaultdict(set)
    event_sets: dict[tuple[str, tuple[str, ...]], set[str]] = defaultdict(set)
    display_votes: dict[str, Counter[str]] = defaultdict(Counter)
    raw_tag_examples: dict[str, Counter[str]] = defaultdict(Counter)
    explicit_displays: dict[str, str] = {}

    def target_keys_for_tag(raw_str: str) -> list[tuple[str, tuple[str, ...], str]]:
        norm = normalize_term(raw_str)
        if norm in taxonomy["scoped_alias_lookup"] and norm not in taxonomy["keyword_to_paths"]:
            out = []
            for c_norm, p_tuple in taxonomy["scoped_alias_lookup"][norm]:
                out.append((c_norm, p_tuple, raw_str))
            return out
        canon_norm, display_hint = resolve_canonical(raw_str)
        if not canon_norm:
            return []
        paths = taxonomy["keyword_to_paths"].get(canon_norm, [["Uncategorized"]])
        return [(canon_norm, tuple(p), display_hint) for p in paths]

    for p in puzzles:
        hunt_id = str(p.get("hunt_id", ""))
        puzzle_id = str(p.get("puzzle_id", ""))
        terms = p.get("raw_tags") or p.get("extracted_terms") or []
        seen_in_puzzle: set[tuple[str, tuple[str, ...]]] = set()
        for raw_t in terms:
            raw_str = str(raw_t).strip()
            for canon_norm, path_tuple, display_hint in target_keys_for_tag(raw_str):
                raw_tag_examples[canon_norm][raw_str] += 1
                if normalize_term(raw_str) not in taxonomy["scoped_alias_lookup"]:
                    if normalize_term(raw_str) in taxonomy["alias_to_canonical"]:
                        explicit_displays[canon_norm] = display_hint
                    else:
                        display_votes[canon_norm][raw_str] += 1

                key = (canon_norm, path_tuple)
                if key not in seen_in_puzzle:
                    seen_in_puzzle.add(key)
                    if hunt_id:
                        hunt_sets[key].add(hunt_id)
                    if puzzle_id:
                        puzzle_sets[key].add(puzzle_id)

    for ev in events:
        event_id = str(ev.get("event_id", ""))
        terms = ev.get("extracted_terms") or []
        seen_in_event: set[tuple[str, tuple[str, ...]]] = set()
        for raw_t in terms:
            for canon_norm, path_tuple, _ in target_keys_for_tag(str(raw_t)):
                key = (canon_norm, path_tuple)
                if key not in seen_in_event:
                    seen_in_event.add(key)
                    if event_id:
                        event_sets[key].add(event_id)

    all_keys = set(puzzle_sets.keys()) | set(event_sets.keys())

    dingwords: list[dict[str, Any]] = []
    review_rows: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    emitted_keys: set[tuple[str, tuple[str, ...]]] = set()
    cat_hunt_sets: dict[tuple[str, ...], set[str]] = defaultdict(set)
    cat_puzzle_sets: dict[tuple[str, ...], set[str]] = defaultdict(set)
    cat_event_sets: dict[tuple[str, ...], set[str]] = defaultdict(set)

    def classify_status(canon_norm: str) -> str:
        if canon_norm in taxonomy["structural_noise"]:
            return "structural_noise"
        if canon_norm in taxonomy["baseline_primitives"]:
            return "baseline_primitive"
        if canon_norm in taxonomy["unobservable_at_release"]:
            return "unobservable_at_release"
        if canon_norm in taxonomy["non_interest_attributes"]:
            return "non_interest_attributes"
        if canon_norm in taxonomy["blocklist"]:
            return "blocklist"
        return "included"

    # Sort deterministically by hunt count desc, puzzle count desc, term asc
    sorted_keys = sorted(
        all_keys,
        key=lambda k: (-len(hunt_sets[k]), -len(puzzle_sets[k]), -len(event_sets[k]), k[0], k[1]),
    )

    for key in sorted_keys:
        canon_norm, path_tuple = key
        path = list(path_tuple)
        hunt_count = len(hunt_sets[key])
        puzzle_count = len(puzzle_sets[key])
        event_count = len(event_sets[key])
        hunt_pct = round(hunt_count / total_puzzle_hunts, 3) if total_puzzle_hunts > 0 else 0.0

        if canon_norm in explicit_displays:
            term_display = explicit_displays[canon_norm]
        elif display_votes[canon_norm]:
            term_display = display_votes[canon_norm].most_common(1)[0][0]
            if len(term_display) >= 2 and term_display[0] in '“"' and term_display[-1] in '”"':
                term_display = term_display[1:-1]
        elif canon_norm in taxonomy["scoped_term_displays"]:
            term_display = taxonomy["scoped_term_displays"][canon_norm]
        else:
            term_display = canon_norm

        aliases = list(taxonomy["scoped_aliases"].get(key, []))
        for a in taxonomy["canonical_aliases"].get(canon_norm, []):
            if a not in aliases:
                aliases.append(a)
        status = classify_status(canon_norm)

        review_rows.append(
            {
                "term": term_display,
                "normalized": canon_norm,
                "status": status,
                "category_path": " > ".join(path),
                "puzzle_hunt_count": hunt_count,
                "puzzle_hunt_pct": hunt_pct,
                "puzzle_count": puzzle_count,
                "calendar_event_count": event_count,
                "aliases": "; ".join(aliases),
                "sample_raw_tags": "; ".join(tag for tag, _ in raw_tag_examples[canon_norm].most_common(5)),
            }
        )

        if status != "included":
            continue
        if puzzle_count < min_puzzles or hunt_count < min_hunts:
            continue

        base_id = slugify(term_display)
        node_id = base_id
        suffix = 2
        while node_id in used_ids:
            node_id = f"{base_id}-{suffix}"
            suffix += 1
        used_ids.add(node_id)
        emitted_keys.add(key)

        if path and path != ["Uncategorized"]:
            for i in range(len(path)):
                prefix_key = tuple(path[: i + 1])
                cat_hunt_sets[prefix_key] |= hunt_sets[key]
                cat_puzzle_sets[prefix_key] |= puzzle_sets[key]
                cat_event_sets[prefix_key] |= event_sets[key]

        dingwords.append(
            {
                "id": node_id,
                "term": term_display,
                "path": path,
                "aliases": aliases,
                "stats": {
                    "puzzle_hunt_count": hunt_count,
                    "total_puzzle_hunts": total_puzzle_hunts,
                    "puzzle_hunt_pct": hunt_pct,
                    "puzzle_count": puzzle_count,
                    "calendar_event_count": event_count,
                },
                "is_custom": False,
            }
        )

    # Ensure every category/subcategory in keyword_to_path is also emitted as a dingword
    category_prefixes: dict[str, tuple[str, list[str]]] = {}
    for path_list_group in taxonomy["keyword_to_paths"].values():
        for path_list in path_list_group:
            for i in range(len(path_list)):
                prefix = path_list[: i + 1]
                cat_name = prefix[-1]
                cat_norm = normalize_term(cat_name)
                if not cat_norm or cat_norm == "uncategorized":
                    continue
                if cat_norm not in category_prefixes:
                    category_prefixes[cat_norm] = (cat_name, prefix)

    for cat_norm in sorted(category_prefixes):
        alias_target = taxonomy["alias_to_canonical"].get(cat_norm)
        is_noncanonical_alias = alias_target is not None and normalize_term(alias_target) != cat_norm
        cat_name, prefix = category_prefixes[cat_norm]
        cat_key = (cat_norm, tuple(prefix))
        if cat_key in emitted_keys or is_noncanonical_alias:
            continue
        if classify_status(cat_norm) != "included":
            continue
        base_id = slugify(cat_name)
        node_id = base_id
        suffix = 2
        while node_id in used_ids:
            node_id = f"{base_id}-{suffix}"
            suffix += 1
        used_ids.add(node_id)
        emitted_keys.add(cat_key)
        dingwords.append(
            {
                "id": node_id,
                "term": cat_name,
                "path": prefix,
                "aliases": list(taxonomy["canonical_aliases"].get(cat_norm, [])),
                "stats": {
                    "puzzle_hunt_count": 0,
                    "total_puzzle_hunts": total_puzzle_hunts,
                    "puzzle_hunt_pct": 0.0,
                    "puzzle_count": 0,
                    "calendar_event_count": 0,
                },
                "is_custom": False,
            }
        )

    # Roll up descendant puzzle/hunt/event counts into every category & subcategory dingword
    for node in dingwords:
        node_path = tuple(node["path"])
        if not node_path or node_path == ("Uncategorized",):
            continue
        if normalize_term(node["term"]) != normalize_term(node_path[-1]):
            continue
        if node_path not in cat_puzzle_sets and node_path not in cat_hunt_sets:
            continue
        h_count = len(cat_hunt_sets[node_path])
        p_count = len(cat_puzzle_sets[node_path])
        e_count = len(cat_event_sets[node_path])
        node["stats"] = {
            "puzzle_hunt_count": h_count,
            "total_puzzle_hunts": total_puzzle_hunts,
            "puzzle_hunt_pct": round(h_count / total_puzzle_hunts, 3) if total_puzzle_hunts > 0 else 0.0,
            "puzzle_count": p_count,
            "calendar_event_count": e_count,
        }

    dingwords.sort(
        key=lambda n: (
            -n["stats"]["puzzle_hunt_count"],
            -n["stats"]["puzzle_count"],
            -n["stats"]["calendar_event_count"],
            n["term"].lower(),
        )
    )

    corpus = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "corpus_summary": {
            "total_puzzle_hunts": total_puzzle_hunts,
            "total_puzzles": total_puzzles,
            "total_calendar_events": total_calendar_events,
        },
        "dingwords": dingwords,
    }

    dingwords_path.parent.mkdir(parents=True, exist_ok=True)
    with dingwords_path.open("w", encoding="utf-8") as fh:
        json.dump(corpus, fh, indent=2, ensure_ascii=False)
        fh.write("\n")

    review_csv_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "term",
        "normalized",
        "status",
        "category_path",
        "puzzle_hunt_count",
        "puzzle_hunt_pct",
        "puzzle_count",
        "calendar_event_count",
        "aliases",
        "sample_raw_tags",
    ]
    with review_csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(review_rows)

    return {
        "total_puzzles": total_puzzles,
        "total_puzzle_hunts": total_puzzle_hunts,
        "total_calendar_events": total_calendar_events,
        "total_review_candidates": len(review_rows),
        "included_dingwords": len(dingwords),
        "filtered_out": len(review_rows) - len(dingwords),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build output/dingwords.json and output/review_candidates.csv.")
    parser.add_argument("--puzzles", type=Path, default=DEFAULT_PUZZLES_PATH)
    parser.add_argument("--events", type=Path, default=DEFAULT_EVENTS_PATH)
    parser.add_argument("--taxonomy", type=Path, default=DEFAULT_TAXONOMY_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_DINGWORDS_PATH)
    parser.add_argument("--review-csv", type=Path, default=DEFAULT_REVIEW_CSV_PATH)
    parser.add_argument("--min-puzzles", type=int, default=1)
    parser.add_argument("--min-hunts", type=int, default=1)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    summary = build_corpus(
        puzzles_path=args.puzzles,
        events_path=args.events,
        taxonomy_path=args.taxonomy,
        dingwords_path=args.output,
        review_csv_path=args.review_csv,
        min_puzzles=args.min_puzzles,
        min_hunts=args.min_hunts,
    )
    logger.info("Corpus built: %s", summary)


if __name__ == "__main__":
    main()
