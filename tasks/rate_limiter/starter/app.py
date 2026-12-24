class App:
    def __init__(self, limiter):
        self.limiter = limiter

    def handle(self, headers, ip):
        """Return (status_code, response_headers)."""
        # TODO: apply rate limiting
        return 200, {}
