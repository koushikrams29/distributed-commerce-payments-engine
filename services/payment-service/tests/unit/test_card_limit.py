from decimal import Decimal

import pytest

from app.core import config
from app.gateway.mock import GatewayStatus, MockPaymentGateway


@pytest.fixture
def card_limit(monkeypatch: pytest.MonkeyPatch) -> Decimal:
    limit = Decimal("10000")
    monkeypatch.setattr(config.settings, "mock_card_limit", limit)
    return limit


def test_charge_above_card_limit_is_declined(card_limit: Decimal) -> None:
    gateway = MockPaymentGateway("success")

    result = gateway.charge(card_limit + Decimal("0.01"), idempotency_key="over-limit")

    assert result.status is GatewayStatus.FAILED


def test_charge_at_card_limit_is_accepted(card_limit: Decimal) -> None:
    gateway = MockPaymentGateway("success")

    result = gateway.charge(card_limit, idempotency_key="at-limit")

    assert result.status is GatewayStatus.SUCCEEDED


def test_zero_card_limit_disables_the_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config.settings, "mock_card_limit", Decimal("0"))

    result = MockPaymentGateway("success").charge(
        Decimal("500000.00"), idempotency_key="no-limit"
    )

    assert result.status is GatewayStatus.SUCCEEDED
