import json
import random
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from app import runner as runner_module
from app.config import Settings
from app.events import EventCalendar
from app.mix import Scenario
from app.people import derive_password
from app.runner import TrafficRunner
from app.state import StateFile
from app.store import Store, StoreError

ADMIN_PASSWORD = "admin-pass-123"
SECRET = "unit-test-secret"


class FakeGateway:
    """Answers the Gateway routes the generator uses, with the same status codes."""

    def __init__(self) -> None:
        self.users: dict[str, str] = {}
        self.stock = {"p-pen": 20, "p-headphones": 2}
        self.orders: dict[str, dict] = {}
        self.orders_by_key: dict[str, dict] = {}
        self.products_status = 200
        self.posted_keys: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        if path == "/api/v1/auth/login":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            if form["username"] == "admin@example.com" and form["password"] == ADMIN_PASSWORD:
                return httpx.Response(200, json={"access_token": "admin"})
            if self.users.get(form["username"]) == form["password"]:
                return httpx.Response(200, json={"access_token": f"user:{form['username']}"})
            return httpx.Response(401, json={"detail": "invalid email or password"})
        if path == "/api/v1/users" and method == "POST":
            body = json.loads(request.content)
            if body["email"] in self.users:
                return httpx.Response(409, json={"detail": "email already registered"})
            self.users[body["email"]] = body["password"]
            return httpx.Response(201, json={"email": body["email"], "role": "shopper"})
        if path == "/api/v1/products" and method == "GET":
            if self.products_status != 200:
                return httpx.Response(self.products_status)
            items = [
                {"id": pid, "name": pid, "price": "100.00", "stock_qty": qty}
                for pid, qty in self.stock.items()
            ]
            return httpx.Response(200, json={"items": items})
        if path.endswith("/restock"):
            pid = path.split("/")[4]
            body = json.loads(request.content)
            self.stock[pid] += body["add_qty"]
            return httpx.Response(200, json={})
        if path == "/api/v1/orders" and method == "POST":
            body = json.loads(request.content)
            self.posted_keys.append(body["idempotency_key"])
            existing = self.orders_by_key.get(body["idempotency_key"])
            if existing is not None:
                return httpx.Response(200, json={"id": existing["id"]})
            short = any(
                item["qty"] > self.stock.get(item["product_id"], 0) for item in body["items"]
            )
            order = {"id": str(uuid.uuid4()), "status": "cancelled" if short else "fulfilled"}
            self.orders[order["id"]] = order
            self.orders_by_key[body["idempotency_key"]] = order
            return httpx.Response(201, json={"id": order["id"]})
        if path.startswith("/api/v1/orders/") and method == "GET":
            order = self.orders[path.rsplit("/", 1)[1]]
            return httpx.Response(200, json={"status": order["status"]})
        return httpx.Response(404)


class _StopLoop(Exception):
    pass


@pytest.fixture
def gateway() -> FakeGateway:
    return FakeGateway()


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        enabled=True,
        gateway_url="http://gateway.test",
        admin_email="admin@example.com",
        admin_password=ADMIN_PASSWORD,
        traffic_secret=SECRET,
        state_path=tmp_path / "state.json",
        restock_threshold=3,
        restock_quantity=25,
        new_customer_probability=0.0,
        max_order_wait_seconds=5,
    )


def _runner(
    gateway: FakeGateway,
    tmp_path: Path,
    *,
    seed: int = 1,
    sleep=lambda _s: None,
) -> TrafficRunner:
    client = httpx.Client(base_url="http://gateway.test", transport=httpx.MockTransport(gateway))
    settings = _settings(tmp_path)
    return TrafficRunner(
        settings=settings,
        store=Store(client, sleep=lambda _s: None),
        state_file=StateFile(settings.state_path),
        calendar=EventCalendar([]),
        rng=random.Random(seed),
        now=lambda: datetime(2026, 11, 28, 12, 0, tzinfo=UTC),
        sleep=sleep,
    )


def _seed_customer(gateway: FakeGateway, tmp_path: Path, email: str) -> TrafficRunner:
    runner = _runner(gateway, tmp_path)
    runner.state.customers.append(email)
    runner.state_file.save(runner.state)
    gateway.users[email] = derive_password(SECRET, email)
    return runner


def test_first_arrival_creates_a_customer_and_remembers_them(
    gateway: FakeGateway, tmp_path: Path
) -> None:
    runner = _runner(gateway, tmp_path)

    runner.tick()

    assert len(runner.state.customers) == 1
    email = runner.state.customers[0]
    assert email.endswith("@traffic.invalid")
    assert gateway.users[email] == derive_password(SECRET, email)
    reloaded = StateFile(tmp_path / "state.json").load()
    assert reloaded.customers == [email]


def test_arrivals_place_orders_and_wait_for_their_outcome(
    gateway: FakeGateway, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner_module, "pick_scenario", lambda rng: Scenario.PURCHASE)
    runner = _seed_customer(gateway, tmp_path, "asha.rao1@traffic.invalid")

    runner.tick()

    assert len(gateway.posted_keys) == 1
    (order,) = gateway.orders.values()
    assert order["status"] == "fulfilled"


def test_low_stock_is_replenished_before_customers_shop(
    gateway: FakeGateway, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner_module, "pick_scenario", lambda rng: Scenario.OVERSELL)
    runner = _seed_customer(gateway, tmp_path, "ravi.iyer2@traffic.invalid")

    runner.tick()

    assert gateway.stock["p-headphones"] == 2 + 25


def test_oversell_arrivals_end_cancelled(
    gateway: FakeGateway, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner_module, "pick_scenario", lambda rng: Scenario.OVERSELL)
    gateway.stock = {"p-headphones": 0}
    runner = _seed_customer(gateway, tmp_path, "meera.nair3@traffic.invalid")
    monkeypatch.setattr(runner, "_replenish", lambda admin, products: None)

    runner.tick()

    (order,) = gateway.orders.values()
    assert order["status"] == "cancelled"


def test_retry_arrivals_send_the_same_key_twice_and_get_one_order(
    gateway: FakeGateway, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner_module, "pick_scenario", lambda rng: Scenario.RETRY)
    runner = _seed_customer(gateway, tmp_path, "karthik.reddy4@traffic.invalid")

    runner.tick()

    assert len(gateway.posted_keys) == 2
    assert gateway.posted_keys[0] == gateway.posted_keys[1]
    assert len(gateway.orders) == 1


def test_a_customer_with_a_wrong_password_is_skipped(
    gateway: FakeGateway, tmp_path: Path
) -> None:
    runner = _seed_customer(gateway, tmp_path, "pooja.das5@traffic.invalid")
    gateway.users["pooja.das5@traffic.invalid"] = "rotated-away"

    runner.tick()

    assert gateway.posted_keys == []


def test_an_empty_catalogue_means_nobody_buys(
    gateway: FakeGateway, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner_module, "pick_scenario", lambda rng: Scenario.OVERSELL)
    gateway.stock = {}
    runner = _seed_customer(gateway, tmp_path, "sanjay.bose6@traffic.invalid")

    runner.tick()

    assert gateway.posted_keys == []


def test_run_forever_survives_gateway_outages(gateway: FakeGateway, tmp_path: Path) -> None:
    gateway.products_status = 503
    sleeps: list[float] = []

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 3:
            raise _StopLoop

    runner = _runner(gateway, tmp_path, sleep=sleep)

    with pytest.raises(_StopLoop):
        runner.run_forever()

    # Three arrivals were scheduled and each failed without ending the loop.
    assert len(sleeps) == 3
    assert all(gap >= 5 for gap in sleeps)


def test_stale_state_recovers_by_advancing_the_customer_numbers(
    gateway: FakeGateway, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The state file was lost while the Gateway still holds customers 1..8.
    # The first arrival gives up after its attempts, saving how far it got;
    # the next one moves past the taken numbers.
    monkeypatch.setattr(
        runner_module,
        "customer_email",
        lambda rng, number: f"user{number}@traffic.invalid",
    )
    for number in range(1, 9):
        gateway.users[f"user{number}@traffic.invalid"] = "taken"
    runner = _runner(gateway, tmp_path)

    with pytest.raises(StoreError):
        runner._new_customer("admin")
    assert runner.state.next_number == 6
    assert StateFile(tmp_path / "state.json").load().next_number == 6

    runner._new_customer("admin")
    assert runner.state.customers == ["user9@traffic.invalid"]
    assert runner.state.next_number == 10
