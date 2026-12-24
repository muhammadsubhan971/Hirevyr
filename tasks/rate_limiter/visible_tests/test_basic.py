from app import App
from limiter import RateLimiter
from store import Store


def make_app():
    return App(RateLimiter(Store(), clock=lambda: 0.0))


def call(app):
    return app.handle({"X-API-Key": "abc"}, "10.0.0.1")[0]


def test_under_limit_is_allowed():
    app = make_app()
    assert all(call(app) == 200 for _ in range(100))


def test_over_limit_is_blocked():
    app = make_app()
    for _ in range(100):
        call(app)
    assert call(app) != 200
