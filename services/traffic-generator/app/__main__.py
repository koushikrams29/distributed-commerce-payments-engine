import logging
import random
import sys
import time

import httpx

from app.config import Settings
from app.events import EventCalendar
from app.runner import TrafficRunner
from app.state import StateFile
from app.store import Store

logger = logging.getLogger("traffic")

IDLE_SECONDS = 3600


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    # One log line per request would drown the per-arrival lines that matter.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings()
    if not settings.enabled:
        # Kill switch. Idle rather than exit so `restart: unless-stopped`
        # does not turn a disabled generator into a restart loop.
        logger.warning("traffic generation is disabled (TRAFFIC_ENABLED=false)")
        while True:
            time.sleep(IDLE_SECONDS)

    missing = [
        name
        for name, value in (
            ("ADMIN_PASSWORD", settings.admin_password),
            ("TRAFFIC_SECRET", settings.traffic_secret),
        )
        if not value
    ]
    if missing:
        sys.exit(f"traffic generator needs {', '.join(missing)} set")

    calendar = EventCalendar.load(settings.calendar_path)
    logger.info("starting; gateway=%s base_interval=%.0fs", settings.gateway_url, settings.base_interval_seconds)
    with httpx.Client(base_url=settings.gateway_url, timeout=20) as client:
        runner = TrafficRunner(
            settings=settings,
            store=Store(client),
            state_file=StateFile(settings.state_path),
            calendar=calendar,
            rng=random.Random(),
        )
        runner.run_forever()


if __name__ == "__main__":
    main()
