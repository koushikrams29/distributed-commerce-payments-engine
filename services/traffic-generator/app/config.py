from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_CALENDAR_PATH = Path(__file__).with_name("events.json")


class Settings(BaseSettings):
    """Read from the environment; see docker-compose.app.yml for the defaults.

    Knobs are TRAFFIC_* (e.g. TRAFFIC_ENABLED). The three values shared with the
    rest of the stack keep their plain names.
    """

    model_config = SettingsConfigDict(env_prefix="TRAFFIC_", extra="ignore", populate_by_name=True)

    # Kill switch: false makes the container idle until it is restarted.
    enabled: bool = True

    gateway_url: str = Field(default="http://gateway:8001", validation_alias="GATEWAY_URL")
    admin_email: str = Field(default="admin@example.com", validation_alias="ADMIN_EMAIL")
    admin_password: str = Field(default="", validation_alias="ADMIN_PASSWORD")

    # Derives every synthetic customer's password. Change it and the existing
    # customers can no longer log in, so the generator creates new ones.
    traffic_secret: str = Field(default="", validation_alias="TRAFFIC_SECRET")

    # Mean gap between arrivals at 1x load. The actual gap is randomized and
    # scaled by time of day, weekday and the event calendar.
    base_interval_seconds: float = Field(default=900.0, gt=0)
    min_gap_seconds: float = Field(default=5.0, gt=0)

    # Local offset from UTC for the time-of-day curve (330 = India, UTC+05:30).
    utc_offset_minutes: int = 330
    calendar_path: Path = DEFAULT_CALENDAR_PATH
    state_path: Path = Path("/data/state.json")

    new_customer_probability: float = Field(default=0.15, ge=0, le=1)
    restock_threshold: int = Field(default=3, ge=0)
    restock_quantity: int = Field(default=25, gt=0)
    max_order_wait_seconds: float = Field(default=20.0, gt=0)
