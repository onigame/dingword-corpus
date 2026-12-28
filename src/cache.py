"""Polite HTTP fetching, robots.txt checking, and disk caching under cache/raw/<source>/."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests

from src.models import CacheManifestEntry

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "dingword-corpus/0.1 (polite puzzle-hunt metadata indexer)"
DEFAULT_CACHE_ROOT = Path("cache/raw")
TRANSIENT_STATUS_CODES = {429, 500, 502, 503, 504}


def hash_url(url: str) -> str:
    """Return a stable 12-character hex hash for a URL."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]


def _extension_for_content_type(content_type: str, url: str) -> str:
    ct = content_type.split(";")[0].strip().lower()
    if ct in ("text/html", "application/xhtml+xml"):
        return ".html"
    if ct == "application/json":
        return ".json"
    if ct in ("text/plain",):
        return ".txt"
    path_suffix = Path(urlparse(url).path).suffix.lower()
    if path_suffix in (".html", ".htm", ".json", ".txt", ".xml"):
        return path_suffix
    return ".html"


class RawCache:
    """Disk cache and polite HTTP client for a single source."""

    def __init__(
        self,
        source: str,
        cache_root: Path | str = DEFAULT_CACHE_ROOT,
        delay: float = 1.5,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = 20.0,
        max_retries: int = 3,
        force_refresh: bool = False,
        respect_robots: bool = True,
    ) -> None:
        self.source = source
        self.cache_root = Path(cache_root)
        self.source_dir = self.cache_root / source
        self.source_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.source_dir / "manifest.jsonl"

        self.delay = max(0.0, delay)
        self.user_agent = user_agent
        self.timeout = timeout
        self.max_retries = max(1, max_retries)
        self.force_refresh = force_refresh
        self.respect_robots = respect_robots

        self._session = requests.Session()
        self._session.headers.update({"User-Agent": self.user_agent})
        self._last_request_at: float = 0.0
        self._robots_cache: dict[str, Optional[RobotFileParser]] = {}
        self._manifest: dict[str, CacheManifestEntry] = self._load_manifest()

    def _load_manifest(self) -> dict[str, CacheManifestEntry]:
        entries: dict[str, CacheManifestEntry] = {}
        if not self.manifest_path.exists():
            return entries
        with self.manifest_path.open("r", encoding="utf-8") as fh:
            for line_num, raw_line in enumerate(fh, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    entry = CacheManifestEntry.from_dict(json.loads(line))
                    entries[entry.url_hash] = entry
                except (json.JSONDecodeError, KeyError, ValueError) as exc:
                    logger.warning(
                        "Skipping malformed manifest line %d in %s: %s",
                        line_num,
                        self.manifest_path,
                        exc,
                    )
        return entries

    def _save_manifest_entry(self, entry: CacheManifestEntry, overwrite_existing: bool) -> None:
        self._manifest[entry.url_hash] = entry
        if overwrite_existing:
            with self.manifest_path.open("w", encoding="utf-8") as fh:
                for item in self._manifest.values():
                    fh.write(item.to_json() + "\n")
        else:
            with self.manifest_path.open("a", encoding="utf-8") as fh:
                fh.write(entry.to_json() + "\n")

    def _sleep_if_needed(self) -> None:
        if self.delay <= 0 or self._last_request_at == 0.0:
            return
        elapsed = time.monotonic() - self._last_request_at
        remaining = self.delay - elapsed
        if remaining > 0:
            time.sleep(remaining)

    def _can_fetch(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._robots_cache:
            robots_url = f"{origin}/robots.txt"
            rp = RobotFileParser()
            try:
                self._sleep_if_needed()
                self._last_request_at = time.monotonic()
                resp = self._session.get(robots_url, timeout=self.timeout)
                if resp.status_code == 200:
                    rp.parse(resp.text.splitlines())
                    self._robots_cache[origin] = rp
                else:
                    self._robots_cache[origin] = None
            except requests.RequestException as exc:
                logger.warning("Failed to fetch robots.txt from %s: %s", robots_url, exc)
                self._robots_cache[origin] = None

        cached_rp = self._robots_cache[origin]
        if cached_rp is None:
            return True
        return cached_rp.can_fetch(self.user_agent, url)

    def get_cached_entry(self, url: str) -> Optional[CacheManifestEntry]:
        """Return manifest entry if URL is cached and its raw file exists on disk."""
        url_hash = hash_url(url)
        entry = self._manifest.get(url_hash)
        if entry is None:
            return None
        if not Path(entry.raw_path).exists():
            return None
        return entry

    def fetch(self, url: str) -> tuple[bytes, CacheManifestEntry, bool]:
        """Fetch URL (or return cached bytes). Returns (content_bytes, entry, from_cache)."""
        url_hash = hash_url(url)
        if not self.force_refresh:
            cached = self.get_cached_entry(url)
            if cached is not None:
                return Path(cached.raw_path).read_bytes(), cached, True

        if not self._can_fetch(url):
            raise PermissionError(f"Blocked by robots.txt for {self.user_agent}: {url}")

        last_exc: Optional[Exception] = None
        response: Optional[requests.Response] = None

        for attempt in range(1, self.max_retries + 1):
            self._sleep_if_needed()
            self._last_request_at = time.monotonic()
            try:
                resp = self._session.get(url, timeout=self.timeout)
                if resp.status_code in TRANSIENT_STATUS_CODES and attempt < self.max_retries:
                    backoff = self.delay * (2 ** (attempt - 1))
                    logger.warning(
                        "HTTP %d for %s (attempt %d/%d); backing off %.1fs",
                        resp.status_code,
                        url,
                        attempt,
                        self.max_retries,
                        backoff,
                    )
                    time.sleep(backoff)
                    continue
                resp.raise_for_status()
                response = resp
                break
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    backoff = self.delay * (2 ** (attempt - 1))
                    logger.warning(
                        "Request error for %s (attempt %d/%d): %s; backing off %.1fs",
                        url,
                        attempt,
                        self.max_retries,
                        exc,
                        backoff,
                    )
                    time.sleep(backoff)
                else:
                    raise

        if response is None:
            raise RuntimeError(f"Failed to fetch {url}: {last_exc}")

        content_type = response.headers.get("Content-Type", "")
        ext = _extension_for_content_type(content_type, url)
        raw_path = self.source_dir / f"{url_hash}{ext}"
        raw_path.write_bytes(response.content)

        already_in_manifest = url_hash in self._manifest
        entry = CacheManifestEntry(
            url_hash=url_hash,
            source=self.source,
            url=url,
            fetched_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            http_status=response.status_code,
            content_type=content_type,
            raw_path=raw_path.as_posix(),
        )
        self._save_manifest_entry(entry, overwrite_existing=already_in_manifest)
        return response.content, entry, False

    def fetch_text(self, url: str, encoding: str = "utf-8") -> tuple[str, CacheManifestEntry, bool]:
        """Fetch URL and decode as text."""
        raw_bytes, entry, from_cache = self.fetch(url)
        return raw_bytes.decode(encoding, errors="replace"), entry, from_cache
