"""Generate real order traffic through a running stack.

    # Local Compose (dashboard on :8080)
    python scripts/traffic_scenarios.py

    # Against a deployed URL
    $env:ADMIN_PASSWORD = "..."
    $env:SHOPPER_PASSWORD = "..."
    python scripts/traffic_scenarios.py --base-url https://your-domain

Scenarios (all place real API traffic through the Gateway, not database rows):

  happy       Shopper order that fulfils end-to-end
  multi       Two-line order (feeds recommendation co-purchase counts)
  stock_fail  Order for more units than available, cancelled, no charge
  idempotent  Same idempotency key twice, giving one order and one charge
  payment_fail
              Temporarily sets MOCK_PAYMENT_OUTCOME=failure on the local
              payment-service container, places an order that cancels, then
              restores success. Skipped unless --with-payment-fail and Docker
              Compose project commerce-local is available.

After stock_fail the script restocks the second product so the catalogue stays usable.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

SHOPPER = (
    "shopper@example.com",
    os.environ.get("SHOPPER_PASSWORD", "shopper-pass-123"),
)
ADMIN = (
    "admin@example.com",
    os.environ.get("ADMIN_PASSWORD", "admin-pass-123"),
)

WIDGET_ID = "22222222-2222-2222-2222-222222222222"
GADGET_ID = "33333333-3333-3333-3333-333333333333"
FINAL = {"fulfilled", "cancelled"}
INFRA = Path(__file__).resolve().parents[1] / "infra"
COMPOSE = [
    "docker",
    "compose",
    "--env-file",
    ".env.dev.local",
    "-p",
    "commerce-local",
    "-f",
    "docker-compose.yml",
    "-f",
    "docker-compose.app.yml",
]


class TrafficFailure(Exception):
    pass


def ok(message: str) -> None:
    print(f"ok    {message}")


def fail(message: str) -> None:
    raise TrafficFailure(message)


def login(client: httpx.Client, email: str, password: str) -> str:
    response = client.post(
        "/api/v1/auth/login", data={"username": email, "password": password}
    )
    if response.status_code != 200:
        fail(f"login failed for {email}: {response.status_code} {response.text}")
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def wait_status(
    client: httpx.Client,
    token: str,
    order_id: str,
    *,
    timeout: float,
) -> str:
    deadline = time.monotonic() + timeout
    status = "pending"
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/orders/{order_id}", headers=auth(token))
        if response.status_code != 200:
            fail(f"get order {order_id}: {response.status_code}")
        status = response.json()["status"]
        if status in FINAL:
            return status
        time.sleep(0.4)
    fail(f"order {order_id} still {status} after {timeout:.0f}s")
    raise AssertionError  # unreachable


def place_order(
    client: httpx.Client,
    shopper_token: str,
    *,
    items: list[dict[str, Any]],
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    key = idempotency_key or f"traffic-{uuid.uuid4()}"
    response = client.post(
        "/api/v1/orders",
        headers=auth(shopper_token),
        json={"idempotency_key": key, "items": items},
    )
    if response.status_code not in {200, 201}:
        fail(f"place order failed: {response.status_code} {response.text}")
    body = response.json()
    body["_http_status"] = response.status_code
    body["_idempotency_key"] = key
    return body


def restock(
    client: httpx.Client, admin_token: str, product_id: str, add_qty: int
) -> None:
    response = client.post(
        f"/api/v1/products/{product_id}/restock",
        headers=auth(admin_token),
        json={"add_qty": add_qty},
    )
    if response.status_code != 200:
        fail(f"restock {product_id}: {response.status_code} {response.text}")


def product_stock(client: httpx.Client, admin_token: str, product_id: str) -> int:
    response = client.get("/api/v1/products", headers=auth(admin_token))
    if response.status_code != 200:
        fail(f"list products: {response.status_code}")
    for item in response.json()["items"]:
        if item["id"] == product_id:
            return int(item["stock_qty"])
    fail(f"product {product_id} missing; is SEED_DEV_PRODUCTS enabled?")
    raise AssertionError


def set_payment_outcome(outcome: str) -> None:
    env = os.environ.copy()
    env["MOCK_PAYMENT_OUTCOME"] = outcome
    result = subprocess.run(
        [*COMPOSE, "up", "-d", "--no-deps", "--force-recreate", "--wait", "payment-service"],
        cwd=INFRA,
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        fail(
            "could not recreate payment-service with "
            f"MOCK_PAYMENT_OUTCOME={outcome}:\n{result.stderr or result.stdout}"
        )


@dataclass
class ScenarioResult:
    name: str
    order_id: str
    status: str


def scenario_happy(
    client: httpx.Client, shopper: str, admin: str, timeout: float
) -> ScenarioResult:
    restock(client, admin, WIDGET_ID, 2)
    order = place_order(
        client, shopper, items=[{"product_id": WIDGET_ID, "qty": 1}]
    )
    status = wait_status(client, shopper, order["id"], timeout=timeout)
    if status != "fulfilled":
        fail(f"happy path expected fulfilled, got {status}")
    ok(f"happy path fulfilled order={order['id']}")
    return ScenarioResult("happy", order["id"], status)


def scenario_multi(
    client: httpx.Client, shopper: str, admin: str, timeout: float
) -> ScenarioResult:
    restock(client, admin, WIDGET_ID, 2)
    restock(client, admin, GADGET_ID, 2)
    order = place_order(
        client,
        shopper,
        items=[
            {"product_id": WIDGET_ID, "qty": 1},
            {"product_id": GADGET_ID, "qty": 1},
        ],
    )
    status = wait_status(client, shopper, order["id"], timeout=timeout)
    if status != "fulfilled":
        fail(f"multi-item expected fulfilled, got {status}")
    ok(f"multi-item fulfilled order={order['id']} (recommendation pairs updated)")
    return ScenarioResult("multi", order["id"], status)


def scenario_stock_fail(
    client: httpx.Client, shopper: str, admin: str, timeout: float
) -> ScenarioResult:
    available = product_stock(client, admin, GADGET_ID)
    qty = available + 5
    order = place_order(
        client, shopper, items=[{"product_id": GADGET_ID, "qty": qty}]
    )
    status = wait_status(client, shopper, order["id"], timeout=timeout)
    if status != "cancelled":
        fail(f"stock_fail expected cancelled, got {status}")
    payment = client.get(
        f"/api/v1/payments/{order['id']}", headers=auth(admin)
    )
    if payment.status_code not in {404, 200}:
        fail(f"unexpected payment lookup: {payment.status_code}")
    if payment.status_code == 200 and payment.json().get("status") not in {
        None,
        "failed",
    }:
        # No charge should succeed when stock never reserved.
        body = payment.json()
        if body.get("status") == "succeeded":
            fail("stock_fail must not leave a succeeded charge")
    restock(client, admin, GADGET_ID, max(5, available))
    ok(f"stock_fail cancelled order={order['id']} (restocked the second product afterward)")
    return ScenarioResult("stock_fail", order["id"], status)


def scenario_idempotent(
    client: httpx.Client, shopper: str, admin: str, timeout: float
) -> ScenarioResult:
    restock(client, admin, WIDGET_ID, 2)
    key = f"traffic-idem-{uuid.uuid4()}"
    first = place_order(
        client,
        shopper,
        items=[{"product_id": WIDGET_ID, "qty": 1}],
        idempotency_key=key,
    )
    second = place_order(
        client,
        shopper,
        items=[{"product_id": WIDGET_ID, "qty": 1}],
        idempotency_key=key,
    )
    if first["id"] != second["id"]:
        fail("idempotent replay returned a different order id")
    if second["_http_status"] != 200:
        fail(f"idempotent replay should be HTTP 200, got {second['_http_status']}")
    status = wait_status(client, shopper, first["id"], timeout=timeout)
    if status != "fulfilled":
        fail(f"idempotent order expected fulfilled, got {status}")
    ok(f"idempotent replay kept one order={first['id']}")
    return ScenarioResult("idempotent", first["id"], status)


def scenario_payment_fail(
    client: httpx.Client, shopper: str, admin: str, timeout: float
) -> ScenarioResult:
    if not (INFRA / ".env.dev.local").exists():
        fail("payment_fail needs infra/.env.dev.local for local Compose")
    try:
        set_payment_outcome("failure")
        restock(client, admin, WIDGET_ID, 2)
        order = place_order(
            client, shopper, items=[{"product_id": WIDGET_ID, "qty": 1}]
        )
        status = wait_status(client, shopper, order["id"], timeout=timeout)
        if status != "cancelled":
            fail(f"payment_fail expected cancelled, got {status}")
        ok(f"payment_fail cancelled order={order['id']}")
        return ScenarioResult("payment_fail", order["id"], status)
    finally:
        set_payment_outcome("success")
        ok("payment-service restored to MOCK_PAYMENT_OUTCOME=success")


SCENARIOS = {
    "happy": scenario_happy,
    "multi": scenario_multi,
    "stock_fail": scenario_stock_fail,
    "idempotent": scenario_idempotent,
    "payment_fail": scenario_payment_fail,
}


def run(
    *,
    base_url: str,
    timeout: float,
    names: list[str],
) -> list[ScenarioResult]:
    results: list[ScenarioResult] = []
    with httpx.Client(base_url=base_url, timeout=20) as client:
        admin_token = login(client, *ADMIN)
        shopper_token = login(client, *SHOPPER)
        ok("admin and shopper authenticated")
        for name in names:
            runner = SCENARIOS[name]
            results.append(runner(client, shopper_token, admin_token, timeout))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate real Gateway order traffic across the main saga paths."
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--timeout", type=float, default=90)
    parser.add_argument(
        "--scenarios",
        default="happy,multi,stock_fail,idempotent",
        help="Comma-separated: " + ",".join(SCENARIOS),
    )
    parser.add_argument(
        "--with-payment-fail",
        action="store_true",
        help="Also run payment_fail (recreates local payment-service briefly).",
    )
    args = parser.parse_args()
    names = [part.strip() for part in args.scenarios.split(",") if part.strip()]
    if args.with_payment_fail and "payment_fail" not in names:
        names.append("payment_fail")
    unknown = [name for name in names if name not in SCENARIOS]
    if unknown:
        sys.exit(f"unknown scenarios: {', '.join(unknown)}")
    try:
        results = run(
            base_url=args.base_url.rstrip("/"),
            timeout=args.timeout,
            names=names,
        )
    except TrafficFailure as error:
        sys.exit(f"FAIL  {error}")
    print()
    print("Scenarios passed:")
    for item in results:
        print(f"  - {item.name:12} {item.status:10} order={item.order_id}")
    print()
    print("Open the console Overview, Orders and Live events pages to see the activity.")


if __name__ == "__main__":
    main()
