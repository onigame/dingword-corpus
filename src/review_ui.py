"""Local web UI for reviewing review_candidates.csv and editing config/taxonomy.json."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup

from src.build_corpus import (
    DEFAULT_DINGWORDS_PATH,
    DEFAULT_EVENTS_PATH,
    DEFAULT_OVERRIDES_PATH,
    DEFAULT_PUZZLES_PATH,
    DEFAULT_REVIEW_CSV_PATH,
    DEFAULT_TAXONOMY_PATH,
    build_corpus,
    load_jsonl,
    load_puzzle_overrides,
    load_taxonomy,
    normalize_term,
)
from src.cache import DEFAULT_CACHE_ROOT

logger = logging.getLogger(__name__)

STATIC_HTML_PATH = Path(__file__).parent / "static" / "review.html"
PILOT_HTML_PATH = Path(__file__).parent / "static" / "pilot.html"
PILOT_JSONL_PATH = Path("parsed/pilot_nonmit.jsonl")
_PUZZLES_CACHE: list[dict[str, Any]] | None = None
_DEVJOE_MANIFEST_INDEX: dict[str, tuple[str, str]] | None = None


def _get_puzzles() -> list[dict[str, Any]]:
    global _PUZZLES_CACHE
    if _PUZZLES_CACHE is None:
        _PUZZLES_CACHE = load_jsonl(DEFAULT_PUZZLES_PATH)
    return _PUZZLES_CACHE


def _get_devjoe_manifest_index() -> dict[str, tuple[str, str]]:
    """Map puzzle_id -> (devjoe_url, raw_path) from cache/raw/devjoe_huntindex/manifest.jsonl."""
    global _DEVJOE_MANIFEST_INDEX
    if _DEVJOE_MANIFEST_INDEX is not None:
        return _DEVJOE_MANIFEST_INDEX
    index: dict[str, tuple[str, str]] = {}
    manifest_path = DEFAULT_CACHE_ROOT / "devjoe_huntindex" / "manifest.jsonl"
    if manifest_path.exists():
        with manifest_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                entry = json.loads(line)
                url = entry.get("url", "")
                if "/huntindex/puzzle/" not in url:
                    continue
                slug = Path(urlparse(url).path).name
                m = re.match(r"^mit(19\d{2}|20\d{2})(.+)$", slug)
                puzzle_id = f"mitmh-{m.group(1)}-{m.group(2)}" if m else slug
                index[puzzle_id] = (url, entry.get("raw_path", ""))
    _DEVJOE_MANIFEST_INDEX = index
    return index


def _extract_solution_url(raw_path: str) -> str:
    if not raw_path:
        return ""
    p = Path(raw_path)
    if not p.exists():
        return ""
    soup = BeautifulSoup(p.read_text(encoding="utf-8", errors="replace"), "lxml")
    for anchor in soup.find_all("a", href=True):
        if anchor.get_text(strip=True).lower() == "solution page":
            return anchor["href"].strip()
    return ""


def _get_examples_for_term(
    term_norm: str,
    taxonomy_path: Path = DEFAULT_TAXONOMY_PATH,
    path_filter: str = "",
) -> list[dict[str, Any]]:
    taxonomy = load_taxonomy(taxonomy_path)
    alias_map = taxonomy["alias_to_canonical"]
    scoped_lookup = taxonomy["scoped_alias_lookup"]
    k2p = taxonomy["keyword_to_paths"]
    overrides = load_puzzle_overrides(DEFAULT_OVERRIDES_PATH)
    manifest_index = _get_devjoe_manifest_index()

    filter_tuple = tuple(s.strip() for s in path_filter.split(">") if s.strip()) if path_filter else None

    matches: list[dict[str, Any]] = []
    for p in _get_puzzles():
        pid = str(p.get("puzzle_id", ""))
        terms = list(p.get("raw_tags") or p.get("extracted_terms") or [])
        ov = overrides.get(pid)
        if ov:
            remove_norms = {normalize_term(t) for t in ov.get("remove", []) if normalize_term(t)}
            terms = [t for t in terms if normalize_term(str(t)) not in remove_norms]
            terms.extend(ov.get("add", []))
        matched = False
        for raw_t in terms:
            norm = normalize_term(str(raw_t))
            if not norm:
                continue
            if norm in scoped_lookup:
                for c_norm, p_tuple in scoped_lookup[norm]:
                    if c_norm == term_norm and (filter_tuple is None or p_tuple == filter_tuple):
                        matched = True
                        break
            if matched:
                break
            canon = normalize_term(alias_map[norm]) if norm in alias_map else norm
            if canon == term_norm:
                if filter_tuple is None:
                    matched = True
                else:
                    paths = [tuple(x) for x in k2p.get(canon, [["Uncategorized"]])]
                    if filter_tuple in paths:
                        matched = True
                if matched:
                    break
        if not matched:
            continue

        devjoe_url, raw_path = manifest_index.get(pid, ("", ""))
        solution_url = _extract_solution_url(raw_path)
        matches.append(
            {
                "puzzle_id": pid,
                "hunt_name": p.get("hunt_name", ""),
                "hunt_year": p.get("hunt_year") or 0,
                "puzzle_title": p.get("puzzle_title", ""),
                "source_url": p.get("source_url", ""),
                "solution_url": solution_url,
                "devjoe_url": devjoe_url,
            }
        )

    matches.sort(key=lambda x: (-x["hunt_year"], x["puzzle_title"]))
    return matches


def _read_state(
    taxonomy_path: Path = DEFAULT_TAXONOMY_PATH,
    review_csv_path: Path = DEFAULT_REVIEW_CSV_PATH,
) -> dict[str, Any]:
    with taxonomy_path.open("r", encoding="utf-8") as fh:
        taxonomy = json.load(fh)

    if not review_csv_path.exists():
        build_corpus(
            puzzles_path=DEFAULT_PUZZLES_PATH,
            events_path=DEFAULT_EVENTS_PATH,
            taxonomy_path=taxonomy_path,
            dingwords_path=DEFAULT_DINGWORDS_PATH,
            review_csv_path=review_csv_path,
        )

    candidates: list[dict[str, Any]] = []
    with review_csv_path.open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            candidates.append(
                {
                    "term": row["term"],
                    "normalized": row["normalized"],
                    "status": row["status"],
                    "category_path": row["category_path"],
                    "puzzle_hunt_count": int(row["puzzle_hunt_count"]),
                    "puzzle_hunt_pct": float(row["puzzle_hunt_pct"]),
                    "puzzle_count": int(row["puzzle_count"]),
                    "calendar_event_count": int(row["calendar_event_count"]),
                    "aliases": row["aliases"],
                    "sample_raw_tags": row["sample_raw_tags"],
                }
            )

    path_set: set[str] = set()
    for p in taxonomy.get("keyword_to_path", {}).values():
        if isinstance(p, list) and p:
            if isinstance(p[0], list):
                for sub in p:
                    if isinstance(sub, list) and sub:
                        path_set.add(" > ".join(str(x) for x in sub))
            else:
                path_set.add(" > ".join(str(x) for x in p))
    paths = sorted(path_set)

    counts = {
        "total": len(candidates),
        "included": sum(1 for c in candidates if c["status"] == "included"),
        "categorized": sum(
            1 for c in candidates if c["status"] == "included" and c["category_path"] != "Uncategorized"
        ),
        "uncategorized": sum(
            1 for c in candidates if c["status"] == "included" and c["category_path"] == "Uncategorized"
        ),
        "structural_noise": sum(1 for c in candidates if c["status"] == "structural_noise"),
        "baseline_primitive": sum(1 for c in candidates if c["status"] == "baseline_primitive"),
        "unobservable_at_release": sum(1 for c in candidates if c["status"] == "unobservable_at_release"),
        "non_interest_attributes": sum(1 for c in candidates if c["status"] == "non_interest_attributes"),
        "blocklist": sum(1 for c in candidates if c["status"] == "blocklist"),
    }

    return {
        "taxonomy": taxonomy,
        "candidates": candidates,
        "paths": paths,
        "counts": counts,
    }


def _annotate_pilot_terms(items: list[dict[str, Any]], taxonomy_path: Path) -> list[dict[str, Any]]:
    """Annotate each pilot item's extracted_terms with corpus status (existing, excluded, or new)."""
    in_corpus: dict[str, str] = {}
    if DEFAULT_DINGWORDS_PATH.exists():
        corpus = json.loads(DEFAULT_DINGWORDS_PATH.read_text(encoding="utf-8"))
        for node in corpus.get("dingwords", []):
            path_str = " > ".join(node.get("path", []))
            in_corpus[normalize_term(node.get("term", ""))] = f"{node['term']} ({path_str})"
            for al in node.get("aliases", []):
                al_n = normalize_term(str(al))
                if al_n and al_n not in in_corpus:
                    in_corpus[al_n] = f"{node['term']} ({path_str})"

    tax = load_taxonomy(taxonomy_path)
    excluded_map: dict[str, str] = {}
    for bucket in (
        "structural_noise",
        "baseline_primitives",
        "unobservable_at_release",
        "non_interest_attributes",
        "blocklist",
    ):
        for norm in tax.get(bucket, set()):
            excluded_map[norm] = bucket

    for item in items:
        statuses = []
        for raw_t in item.get("extracted_terms", []):
            norm = normalize_term(str(raw_t))
            if norm in in_corpus:
                statuses.append({"term": raw_t, "kind": "existing", "info": in_corpus[norm]})
            elif norm in excluded_map:
                statuses.append({"term": raw_t, "kind": "excluded", "info": excluded_map[norm]})
            else:
                statuses.append({"term": raw_t, "kind": "new", "info": "Not in corpus yet"})
        item["term_statuses"] = statuses
    return items


class ReviewHandler(BaseHTTPRequestHandler):
    """HTTP handler serving the review UI and taxonomy state API."""

    taxonomy_path: Path = DEFAULT_TAXONOMY_PATH
    review_csv_path: Path = DEFAULT_REVIEW_CSV_PATH

    def log_message(self, format: str, *args: Any) -> None:
        logger.debug(format, *args)

    def _send_json(self, payload: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            html = STATIC_HTML_PATH.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if self.path == "/pilot":
            html = PILOT_HTML_PATH.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if self.path == "/api/pilot":
            items = _annotate_pilot_terms(load_jsonl(PILOT_JSONL_PATH), self.taxonomy_path)
            self._send_json({"items": items})
            return

        if self.path == "/api/state":
            self._send_json(_read_state(self.taxonomy_path, self.review_csv_path))
            return

        if self.path.startswith("/api/examples"):
            qs = parse_qs(urlparse(self.path).query)
            term_norm = normalize_term(qs.get("term", [""])[0])
            path_filter = qs.get("path", [""])[0]
            if not term_norm:
                self._send_json({"examples": []})
                return
            examples = _get_examples_for_term(term_norm, self.taxonomy_path, path_filter=path_filter)
            self._send_json({"term": term_norm, "examples": examples})
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:
        if self.path == "/api/pilot/vet":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
                pid = str(payload["puzzle_id"])
            except (json.JSONDecodeError, KeyError) as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            items = load_jsonl(PILOT_JSONL_PATH)
            for item in items:
                if item.get("puzzle_id") == pid:
                    item["vet_status"] = str(payload.get("vet_status", "unreviewed"))
                    item["vet_notes"] = str(payload.get("vet_notes", ""))
            with PILOT_JSONL_PATH.open("w", encoding="utf-8") as fh:
                for item in items:
                    fh.write(json.dumps(item, ensure_ascii=False) + "\n")
            self._send_json({"ok": True})
            return

        if self.path != "/api/save":
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
            taxonomy = payload["taxonomy"]
            for key in ("structural_noise", "baseline_primitives", "alias_groups", "keyword_to_path"):
                if key not in taxonomy:
                    raise ValueError(f"Missing taxonomy key: {key}")
        except (json.JSONDecodeError, KeyError, ValueError) as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        with self.taxonomy_path.open("w", encoding="utf-8") as fh:
            json.dump(taxonomy, fh, indent=4, ensure_ascii=False)
            fh.write("\n")

        summary = build_corpus(
            puzzles_path=DEFAULT_PUZZLES_PATH,
            events_path=DEFAULT_EVENTS_PATH,
            taxonomy_path=self.taxonomy_path,
            dingwords_path=DEFAULT_DINGWORDS_PATH,
            review_csv_path=self.review_csv_path,
        )
        state = _read_state(self.taxonomy_path, self.review_csv_path)
        state["build_summary"] = summary
        self._send_json(state)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local taxonomy review UI.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default 8765).")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    server = ThreadingHTTPServer((args.host, args.port), ReviewHandler)
    logger.info("Serving Taxonomy Review UI at http://%s:%d", args.host, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down.")
        server.server_close()


if __name__ == "__main__":
    main()
