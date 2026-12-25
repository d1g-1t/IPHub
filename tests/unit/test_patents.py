from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ip_hub.domain import patents as pt
from ip_hub.domain.enums import PatentKind, PatentStatus
from ip_hub.domain.errors import DeadlineMissed, ValidationFailed
from ip_hub.domain.fees import maintenance_period

INV = PatentKind.INVENTION


def test_term_end_variants():
    assert pt.term_end(INV, date(2020, 5, 5)) == date(2040, 5, 5)
    assert pt.term_end(PatentKind.UTILITY_MODEL, date(2020, 5, 5)) == date(2030, 5, 5)
    assert pt.term_end(PatentKind.INDUSTRIAL_DESIGN, date(2020, 5, 5), design_renewals=4) == date(2045, 5, 5)
    assert pt.term_end(INV, date(2020, 5, 5), extension_months=30) == date(2042, 11, 5)


@pytest.mark.parametrize(
    ("kind", "kwargs"),
    [
        (PatentKind.INDUSTRIAL_DESIGN, {"design_renewals": 5}),
        (INV, {"design_renewals": 1}),
        (PatentKind.UTILITY_MODEL, {"extension_months": 1}),
        (INV, {"extension_months": 61}),
        (INV, {"extension_months": -1}),
    ],
)
def test_term_end_rejects(kind, kwargs):
    with pytest.raises(ValidationFailed):
        pt.term_end(kind, date(2020, 5, 5), **kwargs)


def test_patent_year():
    filing = date(2020, 5, 5)
    assert pt.patent_year(filing, filing) == 1
    assert pt.patent_year(filing, date(2025, 5, 4)) == 5
    assert pt.patent_year(filing, date(2025, 5, 5)) == 6
    with pytest.raises(ValidationFailed):
        pt.patent_year(filing, date(2020, 1, 1))


def test_schedule_for_invention():
    filing = date(2020, 5, 5)
    schedule = pt.maintenance_schedule(INV, filing, expires_on=pt.term_end(INV, filing), paid_through_year=10)
    assert [p.first_year for p in schedule] == [6, 11, 16]
    first = schedule[0]
    assert first.paid
    assert first.opens_on == date(2024, 5, 6)
    assert first.due.nominal_end == date(2025, 5, 5)
    assert first.due.ends_on == date(2025, 5, 5)
    assert first.grace.nominal_end == date(2025, 11, 5)
    assert first.quote.total == 23000
    assert not schedule[1].paid


def test_schedule_for_unrenewed_design_is_empty():
    filing = date(2020, 5, 5)
    end = pt.term_end(PatentKind.INDUSTRIAL_DESIGN, filing)
    assert pt.maintenance_schedule(PatentKind.INDUSTRIAL_DESIGN, filing, expires_on=end) == ()
    utility = pt.maintenance_schedule(
        PatentKind.UTILITY_MODEL, filing, expires_on=pt.term_end(PatentKind.UTILITY_MODEL, filing)
    )
    assert [p.first_year for p in utility] == [6]


def test_states_over_time():
    filing = date(2020, 5, 5)
    end = pt.term_end(INV, filing)

    def state(today, paid=5):
        return pt.patent_state(INV, filing, today, expires_on=end, paid_through_year=paid)

    assert state(date(2025, 1, 1)).status is PatentStatus.IN_FORCE
    assert state(date(2025, 6, 1)).status is PatentStatus.GRACE
    lapsed = state(date(2026, 1, 1))
    assert lapsed.status is PatentStatus.LAPSED_RESTORABLE
    assert lapsed.restoration_until.nominal_end == date(2028, 11, 5)
    assert state(date(2029, 1, 1)).status is PatentStatus.LAPSED
    assert state(date(2041, 1, 1)).status is PatentStatus.EXPIRED
    assert state(date(2039, 1, 1), paid=25).status is PatentStatus.IN_FORCE


def test_restoration_capped_by_term_end():
    term = pt.restoration_deadline(date(2039, 1, 1), date(2040, 5, 5))
    assert term.nominal_end == date(2040, 5, 5)


def test_restoration_quote():
    filing = date(2020, 5, 5)
    end = pt.term_end(INV, filing)
    quote = pt.restoration_quote(INV, filing, date(2026, 6, 1), expires_on=end, paid_through_year=5)
    assert quote.lines[0].code == "1.21"
    assert quote.lines[0].amount == 10000
    assert quote.total == 10000 + 23000
    with pytest.raises(ValidationFailed):
        pt.restoration_quote(INV, filing, date(2024, 6, 1), expires_on=end, paid_through_year=5)
    with pytest.raises(DeadlineMissed):
        pt.restoration_quote(INV, filing, date(2030, 6, 1), expires_on=end, paid_through_year=5)


def test_extended_invention_partial_last_period():
    filing = date(2020, 5, 5)
    end = pt.term_end(INV, filing, extension_months=30)
    last = pt.maintenance_schedule(INV, filing, expires_on=end)[-1]
    assert (last.first_year, last.last_year) == (21, 23)
    assert last.quote.total == 3 * 27000
    with pytest.raises(ValidationFailed):
        maintenance_period(INV, 21, last_year=20)


def test_open_license_start_year():
    assert pt.open_license_start_year(date(2020, 5, 5), date(2027, 1, 1)) == 8


@given(
    st.dates(min_value=date(2000, 1, 1), max_value=date(2030, 12, 31)),
    st.sampled_from(list(PatentKind)),
    st.integers(0, 4),
)
def test_schedule_invariants(filing, kind, renewals):
    end = pt.term_end(kind, filing, design_renewals=renewals if kind is PatentKind.INDUSTRIAL_DESIGN else 0)
    schedule = pt.maintenance_schedule(kind, filing, expires_on=end)
    for period in schedule:
        assert period.opens_on < period.due.nominal_end < period.grace.nominal_end < end
        assert period.grace_quote.total > period.quote.total
        assert pt.patent_year(filing, period.due.nominal_end) == period.first_year
    years = [p.first_year for p in schedule]
    assert years == sorted(years)


@given(st.dates(min_value=date(2000, 1, 1), max_value=date(2060, 12, 31)))
def test_state_is_total(today):
    filing = date(2010, 2, 28)
    end = pt.term_end(INV, filing)
    state = pt.patent_state(INV, filing, today, expires_on=end, paid_through_year=10)
    assert state.status in PatentStatus
    if state.status is PatentStatus.LAPSED_RESTORABLE:
        assert state.restoration_until is not None
        assert state.restoration_until.nominal_end <= end
