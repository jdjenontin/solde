from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from app.core.config import settings


def today() -> date:
    """"Today" in the instance's local timezone, matching how the budget engine
    decides what month it is (`budgets.month_of`)."""
    return datetime.now(UTC).astimezone(ZoneInfo(settings.timezone)).date()
