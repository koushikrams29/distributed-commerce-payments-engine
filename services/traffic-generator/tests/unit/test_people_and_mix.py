import random
import re
from collections import Counter
from decimal import Decimal

import pytest

from app.mix import (
    SCENARIO_WEIGHTS,
    Product,
    Scenario,
    pick_bulk,
    pick_oversell,
    pick_purchase,
    pick_scenario,
)
from app.people import customer_email, derive_password

EMAIL_SHAPE = re.compile(r"^[a-z]+\.[a-z]+\d+@traffic\.invalid$")


def _catalogue() -> list[Product]:
    return [
        Product("p-cheap", "Socks", Decimal("399.00"), 50),
        Product("p-mid", "Bottle", Decimal("899.00"), 4),
        Product("p-pricey", "Headphones", Decimal("4999.00"), 10),
        Product("p-empty", "Sold out", Decimal("1299.00"), 0),
    ]


# --- people ---------------------------------------------------------------


def test_customer_addresses_look_real_and_stay_on_the_invalid_domain() -> None:
    rng = random.Random(3)

    for number in range(1, 50):
        assert EMAIL_SHAPE.match(customer_email(rng, number))


def test_customer_password_is_derived_not_random() -> None:
    first = derive_password("secret", "a.b1@traffic.invalid")
    again = derive_password("secret", "a.b1@traffic.invalid")

    assert first == again
    assert len(first) == 20
    assert first != derive_password("secret", "a.b2@traffic.invalid")
    assert first != derive_password("other", "a.b1@traffic.invalid")


# --- mix ------------------------------------------------------------------


def test_purchase_uses_distinct_in_stock_products_within_stock() -> None:
    rng = random.Random(5)

    for _ in range(300):
        lines = pick_purchase(rng, _catalogue())
        ids = [line.product_id for line in lines]
        assert ids and len(set(ids)) == len(ids)
        assert "p-empty" not in ids
        for line in lines:
            stock = {p.id: p.stock_qty for p in _catalogue()}[line.product_id]
            assert 1 <= line.qty <= stock


def test_purchase_is_empty_when_everything_is_sold_out() -> None:
    sold_out = [Product("x", "Gone", Decimal("10.00"), 0)]

    assert pick_purchase(random.Random(1), sold_out) == []


def test_cheap_items_sell_more_often_than_expensive_ones() -> None:
    rng = random.Random(9)
    counts: Counter[str] = Counter()
    for _ in range(3000):
        counts.update(line.product_id for line in pick_purchase(rng, _catalogue()))

    assert counts["p-cheap"] > counts["p-pricey"]


def test_bulk_buys_several_units_of_an_expensive_item() -> None:
    line = pick_bulk(random.Random(2), _catalogue())

    assert len(line) == 1
    assert line[0].product_id == "p-pricey"
    assert 2 <= line[0].qty <= 4


def test_bulk_falls_back_to_a_purchase_when_nothing_is_expensive() -> None:
    cheap_only = [Product("c", "Pen", Decimal("49.00"), 20)]

    lines = pick_bulk(random.Random(2), cheap_only)

    assert [line.product_id for line in lines] == ["c"]


def test_oversell_asks_for_more_than_is_in_stock() -> None:
    rng = random.Random(4)

    for _ in range(100):
        (line,) = pick_oversell(rng, _catalogue())
        stock = {p.id: p.stock_qty for p in _catalogue()}[line.product_id]
        assert line.qty > stock


def test_scenario_mix_matches_the_configured_weights() -> None:
    rng = random.Random(11)
    counts = Counter(pick_scenario(rng) for _ in range(40_000))

    for scenario, weight in SCENARIO_WEIGHTS:
        assert counts[scenario] / 40_000 == pytest.approx(weight, abs=0.01)
    assert set(counts) == {scenario for scenario, _ in SCENARIO_WEIGHTS}
    assert Scenario.PURCHASE in counts
