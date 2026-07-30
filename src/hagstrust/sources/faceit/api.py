"""Thin REST wrapper for the FACEIT Data API.

Auth: Bearer FACEIT_API_KEY. Free keys are rate-limited (FACEIT docs cite
~500 req/sec but in practice a polite throttle is wise). This client
implements a token-bucket throttle and a 429-aware retry with backoff.

Designed for batch scraping, not interactive web use; httpx is synchronous
here so it composes with ProcessPoolExecutor downstream without async glue.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass

import httpx

from hagstrust.sources.faceit.models import MatchInfo, PlayerInfo

BASE_URL = "https://open.faceit.com/data/v4"
DEFAULT_TIMEOUT = 30.0

log = logging.getLogger(__name__)


class FaceitError(RuntimeError):
    """Anything the server returned that the client couldn't recover from."""


@dataclass
class _RateLimit:
    """Simple per-process token bucket. Not safe across multiprocessing -
    each worker creates its own client and its own bucket, which is correct
    given FACEIT rate-limits per key, not per IP, and we run all scrapers
    under a single key. Workers should keep concurrency low (e.g. 4-8).
    """

    rate_per_sec: float
    burst: int
    _tokens: float = 0.0
    _last_refill: float = 0.0

    def acquire(self) -> None:
        now = time.monotonic()
        if self._last_refill == 0.0:
            self._tokens = float(self.burst)
            self._last_refill = now
        else:
            elapsed = now - self._last_refill
            self._tokens = min(self.burst, self._tokens + elapsed * self.rate_per_sec)
            self._last_refill = now
        if self._tokens < 1.0:
            wait = (1.0 - self._tokens) / self.rate_per_sec
            time.sleep(wait)
            self._tokens = 1.0
        self._tokens -= 1.0


class FaceitClient:
    """Sync httpx-based client for the few endpoints we need.

    Usage:
        with FaceitClient.from_env() as c:
            p = c.get_player_by_nickname("ZywOo")
            for m in c.iter_player_matches(p.player_id, limit=200):
                detail = c.get_match_detail(m.match_id)
                ...
    """

    def __init__(self, api_key: str, *, rate_per_sec: float = 5.0, burst: int = 10):
        if not api_key:
            raise FaceitError("FACEIT_API_KEY is empty")
        self._client = httpx.Client(
            base_url=BASE_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Accept": "application/json",
            },
            timeout=DEFAULT_TIMEOUT,
        )
        self._rate = _RateLimit(rate_per_sec=rate_per_sec, burst=burst)

    @classmethod
    def from_env(cls, **kwargs) -> "FaceitClient":
        key = os.environ.get("FACEIT_API_KEY", "").strip()
        if not key:
            raise FaceitError("FACEIT_API_KEY not set in environment")
        return cls(key, **kwargs)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "FaceitClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ----- low level -------------------------------------------------------

    def _get(self, path: str, params: dict | None = None) -> dict:
        """GET with rate limiting + 429-aware retry. Returns the parsed JSON
        body. Raises FaceitError for any non-recoverable failure.
        """
        attempts = 0
        while True:
            attempts += 1
            self._rate.acquire()
            try:
                r = self._client.get(path, params=params)
            except httpx.RequestError as err:
                if attempts >= 4:
                    raise FaceitError(f"network error after {attempts} tries: {err}") from err
                time.sleep(0.5 * attempts)
                continue

            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                raise FaceitError(f"404 {path} {params or ''}")
            if r.status_code == 429 and attempts < 5:
                retry_after = float(r.headers.get("Retry-After", 2.0))
                log.warning("rate limited; sleeping %.1fs", retry_after)
                time.sleep(retry_after)
                continue
            if 500 <= r.status_code < 600 and attempts < 4:
                time.sleep(2.0 * attempts)
                continue
            raise FaceitError(f"{r.status_code} {path}: {r.text[:200]}")

    # ----- high level ------------------------------------------------------

    def get_player_by_nickname(self, nickname: str) -> PlayerInfo:
        body = self._get("/players", params={"nickname": nickname})
        return PlayerInfo.from_payload(body)

    def get_player_by_id(self, player_id: str) -> PlayerInfo:
        body = self._get(f"/players/{player_id}")
        return PlayerInfo.from_payload(body)

    def iter_player_matches(
        self,
        player_id: str,
        *,
        game: str = "cs2",
        limit: int | None = None,
        page_size: int = 100,
    ) -> Iterator[MatchInfo]:
        """Stream a player's match history in pages of `page_size`.

        Stops after `limit` matches or when the API returns an empty page,
        whichever comes first. The free-key history endpoint caps at the
        most recent ~2000 matches per player.
        """
        offset = 0
        yielded = 0
        while True:
            this_page = page_size
            if limit is not None:
                remaining = limit - yielded
                if remaining <= 0:
                    return
                this_page = min(this_page, remaining)
            body = self._get(
                f"/players/{player_id}/history",
                params={"game": game, "offset": offset, "limit": this_page},
            )
            items = body.get("items") or []
            if not items:
                return
            for item in items:
                yield MatchInfo.from_history_item(item)
                yielded += 1
                if limit is not None and yielded >= limit:
                    return
            offset += len(items)
            # FACEIT history pages sometimes return fewer than requested even
            # when more data exists; if we got nothing new (offset didn't move
            # meaningfully) bail.
            if len(items) < this_page:
                return

    def get_match_detail(self, match_id: str) -> MatchInfo:
        body = self._get(f"/matches/{match_id}")
        return MatchInfo.from_match_detail(body)
