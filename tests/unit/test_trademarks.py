from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ip_hub.domain import trademarks as tm
from ip_hub.domain.enums import OfficeActionKind, RenewalPhase
from ip_hub.domain.errors import DeadlineMissed, ValidationFailed
from ip_hub.domain.terms import add_years

dates = st.dates(min_value=date(2005, 1, 1), max_value=date(2040, 12, 31))


def test_protection_end_counts_from_filing():
    assert tm.protection_end(date(2016, 10, 20)) == date(2026, 10, 20)
    assert tm.protection_end(date(2016, 10, 20), renewals=2) == date(2046, 10, 20)
    with pytest.raises(ValidationFailed):
        tm.protection_end(date(2016, 10, 20), renewals=-1)


def test_renewal_window_phases():
    window = tm.renewal_window(date(2026, 10, 17))
    assert window.opens_on == date(2025, 10, 18)
    assert window.regular.ends_on == date(2026, 10, 19)
    assert window.grace.nominal_end == date(2027, 4, 17)
    assert window.grace.ends_on == date(2027, 4, 19)
    assert window.phase(date(2025, 10, 17)) is RenewalPhase.NOT_YET_OPEN
    assert window.phase(date(2026, 10, 19)) is RenewalPhase.OPEN
    assert window.phase(date(2026, 10, 20)) is RenewalPhase.GRACE
    assert window.phase(date(2027, 4, 20)) is RenewalPhase.LAPSED
    assert window.renewed_expiry == date(2036, 10, 17)


def test_check_renewal_filing():
    assert tm.check_renewal_filing(date(2026, 10, 17), date(2026, 6, 1)) == (RenewalPhase.OPEN, date(2036, 10, 17))
    with pytest.raises(ValidationFailed):
        tm.check_renewal_filing(date(2026, 10, 17), date(2025, 1, 1))
    with pytest.raises(DeadlineMissed):
        tm.check_renewal_filing(date(2026, 10, 17), date(2027, 5, 1))


def test_non_use_exposure():
    exposure = tm.non_use_exposure(date(2020, 3, 10), date(2022, 5, 1), date(2025, 1, 1))
    assert exposure.proposal_allowed_from == date(2023, 3, 11)
    assert exposure.vulnerable_from == date(2025, 5, 2)
    assert not exposure.vulnerable_now
    assert exposure.days_until_vulnerable == 121
    never_used = tm.non_use_exposure(date(2020, 3, 10), None, date(2025, 1, 1))
    assert never_used.vulnerable_now
    with pytest.raises(ValidationFailed):
        tm.non_use_exposure(date(2020, 3, 10), date(2026, 1, 1), date(2025, 1, 1))


def test_non_use_proposal_timeline():
    timeline = tm.non_use_proposal_timeline(date(2026, 3, 2), date(2021, 1, 1))
    assert timeline.reply_until.nominal_end == date(2026, 5, 2)
    assert timeline.lawsuit_until.nominal_end == date(2026, 6, 1)
    assert timeline.next_proposal_from == date(2026, 6, 3)
    with pytest.raises(ValidationFailed):
        tm.non_use_proposal_timeline(date(2023, 1, 1), date(2021, 1, 1))


def test_office_action_terms():
    req = tm.office_action_term(OfficeActionKind.REQUEST_FOR_MATERIALS, date(2026, 2, 2), extension_months=2)
    assert req.response.nominal_end == date(2026, 7, 2)
    assert req.max_extension_months == 6
    notice = tm.office_action_term(OfficeActionKind.PROVISIONAL_REFUSAL_NOTICE, date(2026, 2, 2))
    assert notice.response.nominal_end == date(2026, 8, 2)
    refusal = tm.office_action_term(
        OfficeActionKind.REFUSAL_DECISION,
        date(2026, 2, 2),
        copies_requested_on=date(2026, 3, 1),
        copies_sent_on=date(2026, 3, 20),
    )
    assert refusal.response.trigger == date(2026, 3, 20)
    assert refusal.response.nominal_end == date(2026, 7, 20)
    late_copies = tm.office_action_term(
        OfficeActionKind.REFUSAL_DECISION, date(2026, 2, 2), copies_requested_on=date(2026, 5, 1)
    )
    assert late_copies.response.trigger == date(2026, 2, 2)


@pytest.mark.parametrize(
    ("kind", "kwargs"),
    [
        (OfficeActionKind.REQUEST_FOR_MATERIALS, {"extension_months": 7}),
        (OfficeActionKind.REQUEST_FOR_MATERIALS, {"extension_months": -1}),
        (OfficeActionKind.PROVISIONAL_REFUSAL_NOTICE, {"extension_months": 1}),
        (OfficeActionKind.REFUSAL_DECISION, {"extension_months": 1}),
        (OfficeActionKind.REFUSAL_DECISION, {"copies_requested_on": date(2026, 1, 1)}),
        (OfficeActionKind.REFUSAL_DECISION, {"copies_requested_on": date(2026, 3, 1)}),
        (
            OfficeActionKind.REFUSAL_DECISION,
            {"copies_requested_on": date(2026, 3, 1), "copies_sent_on": date(2026, 2, 20)},
        ),
    ],
)
def test_office_action_validation(kind, kwargs):
    with pytest.raises(ValidationFailed):
        tm.office_action_term(kind, date(2026, 2, 2), **kwargs)


def test_invalidation_window():
    assert tm.invalidation_window(date(2020, 6, 1), relative_grounds=False) is None
    assert tm.invalidation_window(date(2020, 6, 1), relative_grounds=True).nominal_end == date(2025, 6, 1)


@given(dates)
def test_renewal_window_invariants(expiry):
    window = tm.renewal_window(expiry)
    assert window.opens_on <= expiry
    assert (expiry - window.opens_on).days in (364, 365)
    assert window.regular.ends_on >= expiry
    assert window.grace.ends_on > window.regular.ends_on - timedelta(days=1)
    assert window.phase(window.grace.ends_on) is not RenewalPhase.LAPSED
    assert window.phase(window.grace.ends_on + timedelta(days=1)) is RenewalPhase.LAPSED


@given(dates, dates | st.none(), dates)
def test_non_use_never_before_three_years(registration, last_use, today):
    if last_use is not None and last_use > today:
        return
    exposure = tm.non_use_exposure(registration, last_use, today)
    assert exposure.vulnerable_from > add_years(registration, 3)
    if last_use is not None:
        assert exposure.vulnerable_from > add_years(last_use, 3)
    assert exposure.vulnerable_now == (exposure.days_until_vulnerable == 0)
