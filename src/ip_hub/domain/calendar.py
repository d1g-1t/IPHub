from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache

NEW_YEAR_HOLIDAYS = frozenset({1, 2, 3, 4, 5, 6, 8})
HOLIDAYS: tuple[tuple[int, int], ...] = (
    (1, 1),
    (1, 2),
    (1, 3),
    (1, 4),
    (1, 5),
    (1, 6),
    (1, 7),
    (1, 8),
    (2, 23),
    (3, 8),
    (5, 1),
    (5, 9),
    (6, 12),
    (11, 4),
)


@dataclass(frozen=True, slots=True)
class Transfer:
    source: date
    target: date


@dataclass(frozen=True, slots=True)
class YearDecree:
    act: str
    transfers: tuple[Transfer, ...]


def _t(source: str, target: str) -> Transfer:
    return Transfer(date.fromisoformat(source), date.fromisoformat(target))


DECREES: dict[int, YearDecree] = {
    2025: YearDecree(
        "Постановление Правительства РФ от 04.10.2024 № 1335",
        (
            _t("2025-01-04", "2025-05-02"),
            _t("2025-01-05", "2025-12-31"),
            _t("2025-02-23", "2025-05-08"),
            _t("2025-03-08", "2025-06-13"),
            _t("2025-11-01", "2025-11-03"),
        ),
    ),
    2026: YearDecree(
        "Постановление Правительства РФ от 24.09.2025 № 1466",
        (_t("2026-01-03", "2026-01-09"), _t("2026-01-04", "2026-12-31")),
    ),
    2027: YearDecree(
        "Постановление Правительства РФ от 17.09.2026 № 1187",
        (_t("2027-01-02", "2027-11-05"), _t("2027-01-03", "2027-12-31"), _t("2027-02-20", "2027-02-22")),
    ),
}


def _is_weekend(day: date) -> bool:
    return day.weekday() >= 5


@cache
def non_working_days(year: int) -> frozenset[date]:
    decree = DECREES.get(year)
    transfers = decree.transfers if decree else ()
    holidays = {date(year, m, d) for m, d in HOLIDAYS}
    explicit_sources = {t.source for t in transfers}
    off = set(holidays)
    day = date(year, 1, 1)
    while day.year == year:
        if _is_weekend(day):
            off.add(day)
        day += timedelta(days=1)
    for transfer in transfers:
        off.add(transfer.target)
        if transfer.source not in holidays:
            off.discard(transfer.source)
    for holiday in sorted(holidays):
        movable = not (holiday.month == 1 and holiday.day in NEW_YEAR_HOLIDAYS)
        if movable and _is_weekend(holiday) and holiday not in explicit_sources:
            candidate = holiday + timedelta(days=1)
            while candidate in off:
                candidate += timedelta(days=1)
            off.add(candidate)
    return frozenset(off)


def is_working_day(day: date) -> bool:
    return day not in non_working_days(day.year)


def first_working_day_from(day: date) -> date:
    while not is_working_day(day):
        day += timedelta(days=1)
    return day


def is_provisional(year: int) -> bool:
    return year not in DECREES
