"""One arrival at a time: decide what the next shopper does, then do it."""

import logging
import random
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

import httpx

from app.config import Settings
from app.events import EventCalendar
from app.mix import (
    Line,
    Product,
    Scenario,
    pick_bulk,
    pick_oversell,
    pick_purchase,
    pick_scenario,
)
from app.people import customer_email, derive_password
from app.schedule import local_time, next_gap_seconds, rate_multiplier
from app.state import State, StateFile
from app.store import Store, StoreError

logger = logging.getLogger(__name__)

FINAL_STATUSES = frozenset({"fulfilled", "cancelled"})
MAX_ADDRESS_CONFLICTS = 5


class TrafficRunner:
    def __init__(
        self,
        *,
        settings: Settings,
        store: Store,
        state_file: StateFile,
        calendar: EventCalendar,
        rng: random.Random,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings
        self.store = store
        self.state_file = state_file
        self.calendar = calendar
        self.rng = rng
        self._now = now
        self._sleep = sleep
        self.state: State = state_file.load()

    def run_forever(self) -> None:
        while True:
            local = local_time(self._now(), self.settings.utc_offset_minutes)
            multiplier = rate_multiplier(local, self.calendar)
            gap = next_gap_seconds(
                self.rng,
                base_interval_seconds=self.settings.base_interval_seconds,
                multiplier=multiplier,
                min_gap_seconds=self.settings.min_gap_seconds,
            )
            logger.info("next arrival in %.0fs (load x%.2f)", gap, multiplier)
            self._sleep(gap)
            try:
                self.tick()
            except (StoreError, httpx.HTTPError) as error:
                # The Gateway may be restarting or briefly unreachable. Skip this
                # arrival and try again next time instead of stopping.
                logger.warning("arrival skipped: %s", error)

    def tick(self) -> None:
        # Logging in on every arrival costs two requests and never goes stale:
        # access tokens expire long before the arrivals are spaced out.
        admin = self._login_admin()
        products = self.store.list_products(admin)
        self._replenish(admin, products)

        if not self.state.customers or self.rng.random() < self.settings.new_customer_probability:
            self._new_customer(admin)
        email = self.rng.choice(self.state.customers)
        shopper = self.store.login(email, derive_password(self.settings.traffic_secret, email))
        if shopper is None:
            logger.warning("customer %s rejected the derived password; skipping", email)
            return

        scenario = pick_scenario(self.rng)
        lines = self._lines_for(scenario, products)
        if not lines:
            logger.info("nothing to buy: the catalogue is empty or out of stock")
            return
        self._place(shopper, scenario, lines)

    def _lines_for(self, scenario: Scenario, products: list[Product]) -> list[Line]:
        if scenario is Scenario.BULK:
            return pick_bulk(self.rng, products)
        if scenario is Scenario.OVERSELL and products:
            return pick_oversell(self.rng, products)
        # PURCHASE, and RETRY which is a purchase that gets sent twice.
        return pick_purchase(self.rng, products)

    def _place(self, shopper: str, scenario: Scenario, lines: list[Line]) -> None:
        key = str(uuid.uuid4())
        receipt = self.store.place_order(shopper, lines, key)
        if scenario is Scenario.RETRY:
            # The same key again, as a client does after a timeout. It must
            # return the same order and must not charge twice.
            replay = self.store.place_order(shopper, lines, key)
            if replay.order_id != receipt.order_id or not replay.replayed:
                logger.error("idempotent replay created a second order for key %s", key)
        status = self._wait_for_final(shopper, receipt.order_id)
        logger.info(
            "order %s scenario=%s lines=%d status=%s",
            receipt.order_id,
            scenario.value,
            len(lines),
            status,
        )

    def _wait_for_final(self, shopper: str, order_id: str) -> str:
        deadline = time.monotonic() + self.settings.max_order_wait_seconds
        while True:
            status = self.store.order_status(shopper, order_id)
            if status in FINAL_STATUSES or time.monotonic() >= deadline:
                return status
            self._sleep(0.5)

    def _replenish(self, admin: str, products: list[Product]) -> None:
        for product in products:
            if product.stock_qty <= self.settings.restock_threshold:
                self.store.restock(admin, product.id, self.settings.restock_quantity)
                product.stock_qty += self.settings.restock_quantity
                logger.info("restocked %s to %d", product.name, product.stock_qty)

    def _new_customer(self, admin: str) -> None:
        number = self.state.next_number
        for _ in range(MAX_ADDRESS_CONFLICTS):
            email = customer_email(self.rng, number)
            password = derive_password(self.settings.traffic_secret, email)
            created = self.store.create_shopper(admin, email, password)
            number += 1
            if created:
                self.state.customers.append(email)
                self.state.next_number = number
                self.state_file.save(self.state)
                logger.info("new customer %s", email)
                return
        # Remember how far the search got, so a lost state file is recovered
        # over several arrivals instead of retrying the same taken numbers.
        self.state.next_number = number
        self.state_file.save(self.state)
        raise StoreError("customer addresses are taken; advancing the search next time")

    def _login_admin(self) -> str:
        token = self.store.login(self.settings.admin_email, self.settings.admin_password)
        if token is None:
            raise StoreError("admin login rejected; check ADMIN_PASSWORD")
        return token
