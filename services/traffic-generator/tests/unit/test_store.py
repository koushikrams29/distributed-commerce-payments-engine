import json
from decimal import Decimal

import httpx
import pytest

from app.mix import Line
from app.store import Store, StoreError


def _store(handler, sleeps: list[float] | None = None, retries: int = 3) -> Store:
    client = httpx.Client(
        base_url="http://gateway.test", transport=httpx.MockTransport(handler)
    )
    return Store(
        client,
        sleep=(sleeps.append if sleeps is not None else lambda _s: None),
        max_rate_limit_retries=retries,
    )


def test_login_returns_the_access_token() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/auth/login"
        return httpx.Response(200, json={"access_token": "tok"})

    assert _store(handler).login("a@traffic.invalid", "pw") == "tok"


def test_login_returns_none_for_rejected_credentials() -> None:
    store = _store(lambda request: httpx.Response(401, json={"detail": "nope"}))

    assert store.login("a@traffic.invalid", "wrong") is None


def test_rate_limited_requests_wait_for_retry_after_then_succeed() -> None:
    answers = iter([httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200, json={"access_token": "t"})])
    sleeps: list[float] = []

    token = _store(lambda request: next(answers), sleeps).login("a", "b")

    assert token == "t"
    assert sleeps == [7.0]


def test_rate_limit_gives_up_after_the_retry_budget() -> None:
    sleeps: list[float] = []
    store = _store(lambda request: httpx.Response(429), sleeps, retries=2)

    with pytest.raises(StoreError):
        store.list_products("admin")
    assert len(sleeps) == 2


def test_retry_after_is_clamped_to_a_sane_range() -> None:
    answers = iter([
        httpx.Response(429, headers={"Retry-After": "100000"}),
        httpx.Response(429, headers={"Retry-After": "not-a-number"}),
        httpx.Response(200, json={"items": []}),
    ])
    sleeps: list[float] = []

    _store(lambda request: next(answers), sleeps).list_products("admin")

    assert sleeps == [60.0, 12.0]


def test_list_products_parses_prices_as_decimals() -> None:
    body = {"items": [{"id": "p1", "name": "Pen", "price": "249.00", "stock_qty": 12}]}
    store = _store(lambda request: httpx.Response(200, json=body))

    (product,) = store.list_products("admin")

    assert product.price == Decimal("249.00")
    assert product.stock_qty == 12


def test_place_order_reports_replays_from_the_status_code() -> None:
    statuses = iter([201, 200])

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["idempotency_key"] == "k"
        assert payload["items"] == [{"product_id": "p1", "qty": 2}]
        return httpx.Response(next(statuses), json={"id": "order-1"})

    store = _store(handler)
    created = store.place_order("tok", [Line("p1", 2)], "k")
    replayed = store.place_order("tok", [Line("p1", 2)], "k")

    assert created.replayed is False
    assert replayed.replayed is True
    assert replayed.order_id == "order-1"


def test_create_shopper_returns_false_when_the_email_is_taken() -> None:
    assert _store(lambda request: httpx.Response(409)).create_shopper("admin", "a@x.invalid", "pw") is False


def test_create_shopper_raises_on_unexpected_failures() -> None:
    store = _store(lambda request: httpx.Response(500, text="boom"))

    with pytest.raises(StoreError, match="create shopper"):
        store.create_shopper("admin", "a@x.invalid", "pw")


def test_restock_and_status_calls_hit_the_right_routes() -> None:
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        if request.method == "GET":
            return httpx.Response(200, json={"status": "fulfilled"})
        return httpx.Response(200, json={})

    store = _store(handler)
    store.restock("admin", "p1", 25)
    assert store.order_status("tok", "order-1") == "fulfilled"

    assert seen == [
        ("POST", "/api/v1/products/p1/restock"),
        ("GET", "/api/v1/orders/order-1"),
    ]


def test_unexpected_status_on_order_placement_is_a_store_error() -> None:
    store = _store(lambda request: httpx.Response(503, text="down"))

    with pytest.raises(StoreError, match="place order"):
        store.place_order("tok", [Line("p1", 1)], "k")
