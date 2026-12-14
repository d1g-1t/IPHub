from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

MOSCOW = ZoneInfo("Europe/Moscow")


def utcnow() -> datetime:
    return datetime.now(UTC)


def moscow_date(value: datetime | None = None) -> date:
    return (value or utcnow()).astimezone(MOSCOW).date()
