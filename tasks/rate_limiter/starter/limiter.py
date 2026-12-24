import time


class RateLimiter:
    def __init__(self, store, limit=100, window=60, clock=time.monotonic):
        self.store = store
        self.limit = limit
        self.window = window
        self.clock = clock

    def allow(self, key):
        """Return (allowed, retry_after_seconds)."""
        # TODO: enforce the limit
        return True, 0
