import time
from concurrent.futures import ThreadPoolExecutor

from app import App
from limiter import RateLimiter
from store import Store


class SlowStore(Store):
    """Widens the gap between read and write to expose races."""

    def get(self, key):
        value = super().get(key)
        time.sleep(0.002)
        return value


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def make_app(store=None, clock=None):
    return App(RateLimiter(store or Store(), clock=clock or Clock()))


def fill(app, key="abc"):
    for _ in range(100):
        app.handle({"X-API-Key": key}, "10.0.0.1")


def test_blocked_response():
    app = make_app()
    fill(app)
    status, headers = app.handle({"X-API-Key": "abc"}, "10.0.0.1")
    assert status == 429
    assert int(headers["Retry-After"]) > 0


def test_client_cannot_change_identity():
    app = make_app()
    fill(app)
    spoofed = {"X-API-Key": "abc", "X-Client-Id": "new", "X-Forwarded-For": "1.2.3.4"}
    assert app.handle(spoofed, "10.0.0.2")[0] == 429


def test_clients_are_separate():
    app = make_app()
    fill(app)
    assert app.handle({"X-API-Key": "other"}, "10.0.0.1")[0] == 200


def test_limit_resets():
    clock = Clock()
    app = make_app(clock=clock)
    fill(app)
    clock.now = 61.0
    assert app.handle({"X-API-Key": "abc"}, "10.0.0.1")[0] == 200


def test_concurrent_burst():
    app = make_app(store=SlowStore())
    with ThreadPoolExecutor(max_workers=50) as pool:
        results = list(pool.map(
            lambda _: app.handle({"X-API-Key": "abc"}, "10.0.0.1")[0],
            range(150),
        ))
    assert results.count(200) == 100
