"""The parts of the Gateway API the generator uses, behind one small client."""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

import httpx

from app.mix import Line, Product

logger = logging.getLogger(__name__)

MAX_RETRY_AFTER_SECONDS = 60.0


class StoreError(Exception):
    """The Gateway answered in a way the generator cannot continue from."""


@dataclass(frozen=True)
class OrderReceipt:
    order_id: str
    replayed: bool  # the idempotency key was already known


class Store:
    def __init__(
        self,
        client: httpx.Client,
        *,
        sleep: Callable[[float], None] = time.sleep,
        max_rate_limit_retries: int = 3,
    ) -> None:
        self._client = client
        self._sleep = sleep
        self._max_retries = max_rate_limit_retries

    def login(self, email: str, password: str) -> str | None:
        """Return an access token, or None when the credentials are rejected."""
        response = self._send(
            "POST",
            "/api/v1/auth/login",
            data={"username": email, "password": password},
        )
        if response.status_code == 401:
            return None
        _expect(response, 200, "login")
        return response.json()["access_token"]

    def create_shopper(self, admin_token: str, email: str, password: str) -> bool:
        """Return False when the email is already taken."""
        response = self._send(
            "POST",
            "/api/v1/users",
            headers=_bearer(admin_token),
            json={"email": email, "password": password},
        )
        if response.status_code == 409:
            return False
        _expect(response, 201, "create shopper")
        return True

    def list_products(self, admin_token: str) -> list[Product]:
        response = self._send("GET", "/api/v1/products", headers=_bearer(admin_token))
        _expect(response, 200, "list products")
        return [
            Product(
                id=item["id"],
                name=item["name"],
                price=Decimal(str(item["price"])),
                stock_qty=int(item["stock_qty"]),
            )
            for item in response.json()["items"]
        ]

    def restock(self, admin_token: str, product_id: str, qty: int) -> None:
        response = self._send(
            "POST",
            f"/api/v1/products/{product_id}/restock",
            headers=_bearer(admin_token),
            json={"add_qty": qty},
        )
        _expect(response, 200, "restock")

    def place_order(
        self, shopper_token: str, lines: list[Line], idempotency_key: str
    ) -> OrderReceipt:
        response = self._send(
            "POST",
            "/api/v1/orders",
            headers=_bearer(shopper_token),
            json={
                "idempotency_key": idempotency_key,
                "items": [{"product_id": line.product_id, "qty": line.qty} for line in lines],
            },
        )
        _expect(response, (200, 201), "place order")
        return OrderReceipt(
            order_id=response.json()["id"],
            replayed=response.status_code == 200,
        )

    def order_status(self, shopper_token: str, order_id: str) -> str:
        response = self._send(
            "GET", f"/api/v1/orders/{order_id}", headers=_bearer(shopper_token)
        )
        _expect(response, 200, "order status")
        return response.json()["status"]

    def _send(self, method: str, path: str, **kwargs) -> httpx.Response:
        """Honour Retry-After on 429 so the auth limiter only slows us down."""
        for attempt in range(self._max_retries + 1):
            response = self._client.request(method, path, **kwargs)
            if response.status_code != 429 or attempt == self._max_retries:
                return response
            delay = _retry_after(response)
            logger.info("rate limited on %s %s; waiting %.0fs", method, path, delay)
            self._sleep(delay)
        raise AssertionError("unreachable")


def _expect(response: httpx.Response, expected: int | tuple[int, ...], what: str) -> None:
    allowed = (expected,) if isinstance(expected, int) else expected
    if response.status_code not in allowed:
        raise StoreError(f"{what} failed: HTTP {response.status_code} {response.text[:200]}")


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _retry_after(response: httpx.Response) -> float:
    raw = response.headers.get("Retry-After", "")
    try:
        seconds = float(raw)
    except ValueError:
        seconds = 12.0
    return min(max(seconds, 1.0), MAX_RETRY_AFTER_SECONDS)
