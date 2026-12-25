from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ip_hub.domain import calendar, terms

dates = st.dates(min_value=date(2000, 1, 1), max_value=date(2090, 12, 31))


def test_month_end_clamps_to_last_day():
    assert terms.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert terms.add_years(date(2024, 2, 29), 1) == date(2025, 2, 28)


def test_term_shifts_from_weekend_to_first_working_day_from():
    term = terms.term_in_months(date(2026, 8, 17), 2)
    assert term.nominal_end == date(2026, 10, 17)
    assert term.ends_on == date(2026, 10, 19)
    assert term.shifted
    assert terms.SHIFT in term.basis


def test_term_respects_decree_transfer_2027():
    assert not calendar.is_working_day(date(2027, 11, 5))
    term = terms.fixed_date_term(date(2027, 11, 4))
    assert term.ends_on == date(2027, 11, 8)


def test_new_year_holidays_2026():
    assert not calendar.is_working_day(date(2026, 1, 9))
    assert calendar.first_working_day_from(date(2025, 12, 31)) == date(2026, 1, 12)
    assert calendar.first_working_day_from(date(2026, 1, 12)) == date(2026, 1, 12)


def test_provisional_year_flagged():
    term = terms.term_in_years(date(2027, 3, 3), 3)
    assert term.provisional
    assert any("не утверждён" in b for b in term.basis)
    assert not terms.term_in_days(date(2026, 3, 3), 10).provisional


def test_missed_and_days_left():
    term = terms.term_in_days(date(2026, 3, 2), 10)
    assert term.days_left(date(2026, 3, 10)) == 2
    assert not term.missed(term.ends_on)
    assert term.missed(term.ends_on + timedelta(days=1))


@given(dates, st.integers(min_value=0, max_value=240))
def test_add_months_properties(day, months):
    result = terms.add_months(day, months)
    assert result >= day
    assert (result.year - day.year) * 12 + result.month - day.month == months
    assert result.day <= day.day


@given(dates, st.integers(min_value=1, max_value=36))
def test_term_end_is_working_day_and_not_before_nominal(day, months):
    term = terms.term_in_months(day, months)
    assert term.ends_on >= term.nominal_end
    assert calendar.is_working_day(term.ends_on)
    assert (term.ends_on - term.nominal_end).days <= 12
    assert term.shifted == (term.ends_on != term.nominal_end)


@given(dates)
def test_first_working_day_from_is_minimal(day):
    nxt = calendar.first_working_day_from(day)
    assert nxt >= day
    assert calendar.is_working_day(nxt)
    assert all(not calendar.is_working_day(day + timedelta(days=i)) for i in range((nxt - day).days))


@pytest.mark.parametrize("year", [2025, 2026, 2027])
def test_decreed_years_not_provisional(year):
    assert not calendar.is_provisional(year)
    assert calendar.is_provisional(2028)
