"""Rate-limiter plugin "memory": counts with a sliding window, in the panel's memory, or in the panel's storage when it
runs several worker processes (PANEL_WORKERS > 1: every process then counts the same requests).

The sliding window is estimated from two fixed windows (the current and the previous minute, weighted by how much
of the previous one still counts), the method large proxies use: constant memory per key, no burst of twice the
limit at the edge of a minute.
"""

from __future__ import annotations

import math
import threading
import time
from typing import Any

from sudoo.config import Settings

from .base import Decision

COLLECTION = "rate_limits"


class MemoryRateLimiter:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._lock = threading.Lock()
        # (key, seconds of its window, window number) -> requests: windows of different lengths are numbered apart
        self._counts: dict[tuple[str, int, int], int] = {}
        self._cleaned = 0  # the minute
        self._swept = 0

    def hit(self, key: str, limit: int, window_seconds: int = 60) -> Decision:
        if int(getattr(self._settings, "panel_workers", 1) or 1) > 1:
            return self._shared_hit(key, limit, window_seconds)
        now = time.time()
        window = int(now // window_seconds)
        elapsed = (now % window_seconds) / window_seconds
        reset = math.ceil(window_seconds * (1 - elapsed))
        with self._lock:
            previous = self._counts.get((key, window_seconds, window - 1), 0)
            current = self._counts.get((key, window_seconds, window), 0)
            estimate = previous * (1 - elapsed) + current
            if estimate + 1 > limit:
                return Decision(False, limit, 0, max(1, reset))
            self._counts[(key, window_seconds, window)] = current + 1
            if int(now // 60) != self._cleaned:  # forget windows older than the previous one of their own length
                self._cleaned = int(now // 60)
                for old in [k for k in self._counts if k[2] < int(now // k[1]) - 1]:
                    del self._counts[old]
        return Decision(True, limit, max(0, int(limit - estimate - 1)), reset)

    def _shared_hit(self, key: str, limit: int, window_seconds: int) -> Decision:
        """The same count in the panel's storage: checked and counted in one write, for every worker process.

        The time is read inside that write, not before it: a request whose time was read before it waited for the
        storage (its first use opens and prepares it, which can take a second) could otherwise bring a window that
        another worker has already left, and start the count again from nothing. A window older than the stored
        one is counted in the stored one."""
        from sudoo.storage import storage

        seen: list[tuple[float, int, int]] = []  # (estimate, window, seconds to the next window)

        def count(found: dict[str, Any] | None) -> dict[str, Any]:
            now = time.time()
            window = int(now // window_seconds)
            elapsed = (now % window_seconds) / window_seconds
            doc = dict(found or {})
            if int(doc.get("s") or 60) != window_seconds:  # counted in windows of another length: numbered apart
                doc = {}
            if int(doc.get("w") or 0) > window:  # the clock went back a little: never back to an earlier window
                window, elapsed = int(doc["w"]), 0.0
            if doc.get("w") != window:  # a new window: the current one becomes the previous one (or nothing)
                doc = {
                    "w": window,
                    "s": window_seconds,
                    "cur": 0,
                    "prev": int(doc.get("cur") or 0) if doc.get("w") == window - 1 else 0,
                }
            estimate = doc["prev"] * (1 - elapsed) + doc["cur"]
            seen.append((estimate, window, math.ceil(window_seconds * (1 - elapsed))))
            if estimate + 1 <= limit:
                doc["cur"] += 1
            return doc

        storage().change(COLLECTION, key, count)
        estimate, window, reset = seen[-1]
        now = time.time()
        if int(now // 60) != self._swept:  # forget keys without a request in their current or previous window

            def ended(doc: dict[str, Any]) -> bool:
                return int(doc.get("w") or 0) < int(now // int(doc.get("s") or 60)) - 1

            self._swept = int(now // 60)
            for old, doc in storage().all(COLLECTION).items():
                if ended(doc):
                    storage().change(COLLECTION, old, lambda d: None if d is None or ended(d) else d)
        if estimate + 1 > limit:
            return Decision(False, limit, 0, max(1, reset))
        return Decision(True, limit, max(0, int(limit - estimate - 1)), reset)
