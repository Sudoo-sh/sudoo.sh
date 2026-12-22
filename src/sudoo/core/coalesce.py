"""Work asked for many times runs in one background thread per key, never one per request.

A burst of pushes asks for the same work (check this instance's repository, read its waiting commits) again and
again. `Coalesced.ask(key, fn)` starts a thread only when none works for `key`; asked while one does, the newest `fn`
runs once more after the current one, however many times it was asked meanwhile.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

Work = Callable[[], object]
LOG = logging.getLogger(__name__)


def in_a_thread(fn: Work) -> None:
    threading.Thread(target=fn, daemon=True, name="coalesced").start()


class Coalesced:
    def __init__(self, spawn: Callable[[Work], object] = in_a_thread) -> None:
        self._spawn = spawn
        self._next: dict[str, Work | None] = {}  # key -> what runs after the current work (None: nothing)
        self._lock = threading.Lock()

    def ask(self, key: str, fn: Work) -> bool:
        """Run `fn` for `key` in the background. True when it starts now; False when the worker of `key` runs it once
        its current work is done (a later request replaces it)."""
        with self._lock:
            if key in self._next:
                self._next[key] = fn
                return False
            self._next[key] = None
        try:
            self._spawn(lambda: self._work(key, fn))
        except BaseException:
            with self._lock:
                self._next.pop(key, None)
            raise
        return True

    def working(self) -> int:
        """How many keys have a worker now."""
        with self._lock:
            return len(self._next)

    def _work(self, key: str, fn: Work) -> None:
        current: Work | None = fn
        while current is not None:
            try:
                current()
            except Exception:  # noqa: BLE001 - one failure never stops the next request's work
                LOG.exception("background work for %s failed", key)
            with self._lock:
                current = self._next[key]
                if current is None:
                    del self._next[key]
                else:
                    self._next[key] = None
