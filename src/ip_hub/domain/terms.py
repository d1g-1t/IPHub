import calendar as _cal
from dataclasses import dataclass
from datetime import date, timedelta

from ip_hub.domain.calendar import first_working_day_from, is_provisional

START = "ст. 191 ГК РФ: течение срока начинается на следующий день после календарной даты или события"
END_YEARS = "п. 1 ст. 192 ГК РФ: срок, исчисляемый годами, истекает в соответствующие месяц и число последнего года"
END_MONTHS = (
    "п. 3 ст. 192 ГК РФ: срок, исчисляемый месяцами, истекает в соответствующее число последнего месяца; "
    "при отсутствии такого числа — в последний день месяца"
)
SHIFT = (
    "ст. 193 ГК РФ: если последний день срока приходится на нерабочий день, срок оканчивается в ближайший рабочий день"
)
PROVISIONAL = "производственный календарь на {year} год не утверждён — учтены только выходные и праздники ст. 112 ТК РФ"


def add_months(day: date, months: int) -> date:
    total = day.month - 1 + months
    year, month = day.year + total // 12, total % 12 + 1
    return date(year, month, min(day.day, _cal.monthrange(year, month)[1]))


def add_years(day: date, years: int) -> date:
    return add_months(day, years * 12)


@dataclass(frozen=True, slots=True)
class Term:
    trigger: date
    nominal_end: date
    ends_on: date
    basis: tuple[str, ...]

    @property
    def shifted(self) -> bool:
        return self.ends_on != self.nominal_end

    @property
    def provisional(self) -> bool:
        return is_provisional(self.nominal_end.year)

    def missed(self, today: date) -> bool:
        return today > self.ends_on

    def days_left(self, today: date) -> int:
        return (self.ends_on - today).days


def _finish(trigger: date, nominal: date, basis: list[str]) -> Term:
    ends_on = first_working_day_from(nominal)
    if ends_on != nominal:
        basis.append(SHIFT)
    if is_provisional(nominal.year):
        basis.append(PROVISIONAL.format(year=nominal.year))
    return Term(trigger=trigger, nominal_end=nominal, ends_on=ends_on, basis=tuple(basis))


def term_in_months(trigger: date, months: int, *norms: str) -> Term:
    return _finish(trigger, add_months(trigger, months), [*norms, START, END_MONTHS])


def term_in_years(trigger: date, years: int, *norms: str) -> Term:
    return _finish(trigger, add_years(trigger, years), [*norms, START, END_YEARS])


def term_in_days(trigger: date, days: int, *norms: str) -> Term:
    return _finish(trigger, trigger + timedelta(days=days), [*norms, START])


def fixed_date_term(day: date, *norms: str) -> Term:
    return _finish(day, day, list(norms))
