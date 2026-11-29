"""What shoppers buy, and how often each kind of order happens."""

import enum
import random
from dataclasses import dataclass
from decimal import Decimal


@dataclass
class Product:
    id: str
    name: str
    price: Decimal
    stock_qty: int


@dataclass(frozen=True)
class Line:
    product_id: str
    qty: int


class Scenario(enum.Enum):
    PURCHASE = "purchase"  # ordinary basket, usually fulfilled
    BULK = "bulk"  # several units of an expensive item, may exceed the card limit
    OVERSELL = "oversell"  # asks for more than is in stock, cancelled
    RETRY = "retry"  # a client retries the same request with its idempotency key


SCENARIO_WEIGHTS: tuple[tuple[Scenario, float], ...] = (
    (Scenario.PURCHASE, 0.88),
    (Scenario.BULK, 0.03),
    (Scenario.OVERSELL, 0.04),
    (Scenario.RETRY, 0.05),
)

BASKET_SIZE_WEIGHTS: tuple[tuple[int, float], ...] = ((1, 0.60), (2, 0.25), (3, 0.10), (4, 0.05))
BULK_THRESHOLD = Decimal("2000")


def pick_scenario(rng: random.Random) -> Scenario:
    scenarios, weights = zip(*SCENARIO_WEIGHTS)
    return rng.choices(scenarios, weights=weights, k=1)[0]


def pick_purchase(rng: random.Random, products: list[Product]) -> list[Line]:
    """Cheap items sell more often, and a shopper rarely takes two of anything."""
    in_stock = [product for product in products if product.stock_qty > 0]
    if not in_stock:
        return []
    sizes, size_weights = zip(*BASKET_SIZE_WEIGHTS)
    wanted = rng.choices(sizes, weights=size_weights, k=1)[0]
    candidates = list(in_stock)
    lines: list[Line] = []
    for _ in range(min(wanted, len(candidates))):
        weights = [1.0 / max(float(product.price), 1.0) ** 0.5 for product in candidates]
        product = rng.choices(candidates, weights=weights, k=1)[0]
        candidates.remove(product)
        qty = 1 if rng.random() < 0.85 else 2
        lines.append(Line(product_id=product.id, qty=min(qty, product.stock_qty)))
    return lines


def pick_bulk(rng: random.Random, products: list[Product]) -> list[Line]:
    expensive = [p for p in products if p.price >= BULK_THRESHOLD and p.stock_qty > 0]
    if not expensive:
        return pick_purchase(rng, products)
    product = rng.choice(expensive)
    qty = min(rng.randint(2, 4), product.stock_qty)
    return [Line(product_id=product.id, qty=qty)]


def pick_oversell(rng: random.Random, products: list[Product]) -> list[Line]:
    product = rng.choice(products)
    return [Line(product_id=product.id, qty=product.stock_qty + rng.randint(1, 3))]
