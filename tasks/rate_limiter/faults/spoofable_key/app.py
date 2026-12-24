class App:
    def __init__(self, limiter):
        self.limiter = limiter

    def handle(self, headers, ip):
        """Return (status_code, response_headers)."""
        key = headers.get("X-Client-Id") or headers.get("X-API-Key") or ip
        allowed, retry_after = self.limiter.allow(key)
        if not allowed:
            return 429, {"Retry-After": str(retry_after)}
        return 200, {}
