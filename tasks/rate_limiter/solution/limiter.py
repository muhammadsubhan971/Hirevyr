import math
import threading
import time


class RateLimiter:
    def __init__(self, store, limit=100, window=60, clock=time.monotonic):
        self.store = store
        self.limit = limit
        self.window = window
        self.clock = clock
        self._lock = threading.Lock()

    def allow(self, key):
        """Return (allowed, retry_after_seconds)."""
        # Lock makes read and write one atomic step
        with self._lock:
            now = self.clock()
            hits = [t for t in self.store.get(key) if now - t < self.window]
            if len(hits) >= self.limit:
                return False, math.ceil(self.window - (now - hits[0]))
            hits.append(now)
            self.store.set(key, hits)
            return True, 0
