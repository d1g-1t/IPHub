from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ip_hub.domain import enforcement as enf
from ip_hub.domain.enums import CaseStage, CompensationMethod, Forum, PartyKind, Remedy
from ip_hub.domain.errors import TransitionNotAllowed, ValidationFailed

LE = PartyKind.LEGAL_ENTITY


def test_claim_required_between_businesses_for_compensation():
    req = enf.claim_requirement(
        LE, PartyKind.ENTREPRENEUR, Forum.ARBITRAZH, frozenset({Remedy.COMPENSATION}), date(2026, 9, 1)
    )
    assert req.required
    assert req.answer_term.nominal_end == date(2026, 10, 1)
    assert req.earliest_suit == date(2026, 10, 2)


def test_claim_not_required():
    assert not enf.claim_requirement(LE, LE, Forum.ARBITRAZH, frozenset({Remedy.INJUNCTION})).required
    assert not enf.claim_requirement(LE, PartyKind.CITIZEN, Forum.GENERAL, frozenset({Remedy.DAMAGES})).required
    pending = enf.claim_requirement(LE, LE, Forum.ARBITRAZH, frozenset({Remedy.DAMAGES}))
    assert pending.required
    assert pending.earliest_suit is None


def test_claim_contract_term_and_validation():
    req = enf.claim_requirement(
        LE, LE, Forum.ARBITRAZH, frozenset({Remedy.DAMAGES}), date(2026, 9, 1), contract_days=10
    )
    assert req.answer_term.nominal_end == date(2026, 9, 11)
    with pytest.raises(ValidationFailed):
        enf.claim_requirement(LE, LE, Forum.ARBITRAZH, frozenset({Remedy.DAMAGES}), date(2026, 9, 1), contract_days=0)
    with pytest.raises(ValidationFailed):
        enf.claim_requirement(LE, LE, Forum.ARBITRAZH, frozenset())


def test_compensation_ranges():
    fixed = enf.compensation_range(CompensationMethod.FIXED, infringement_on=date(2026, 5, 1))
    assert (fixed.minimum, fixed.maximum, fixed.warnings) == (Decimal(10000), Decimal(10_000_000), ())
    multi = enf.compensation_range(CompensationMethod.FIXED, infringement_on=date(2026, 5, 1), objects_in_one_item=3)
    assert multi.maximum == Decimal(20_000_000)
    good_faith = enf.compensation_range(
        CompensationMethod.FIXED, infringement_on=date(2026, 5, 1), good_faith_entrepreneur=True
    )
    assert good_faith.maximum == Decimal(500_000)
    double = enf.compensation_range(
        CompensationMethod.DOUBLE_GOODS_VALUE, infringement_on=date(2026, 5, 1), base_value=Decimal(1000)
    )
    assert double.minimum == double.maximum == Decimal(2000)
    several = enf.compensation_range(
        CompensationMethod.DOUBLE_RIGHT_VALUE,
        infringement_on=date(2026, 5, 1),
        base_value=Decimal(1000),
        objects_in_one_item=2,
    )
    assert several.minimum_exclusive
    assert (several.minimum, several.maximum) == (Decimal(1000), Decimal(2000))
    gf_value = enf.compensation_range(
        CompensationMethod.DOUBLE_GOODS_VALUE,
        infringement_on=date(2026, 5, 1),
        base_value=Decimal(1000),
        good_faith_entrepreneur=True,
    )
    assert not gf_value.minimum_exclusive
    old = enf.compensation_range(CompensationMethod.FIXED, infringement_on=date(2025, 12, 1))
    assert old.warnings == (enf.TRANSITION_WARNING,)


@pytest.mark.parametrize(
    ("method", "kwargs"),
    [
        (CompensationMethod.FIXED, {"base_value": Decimal(1)}),
        (CompensationMethod.DOUBLE_GOODS_VALUE, {}),
        (CompensationMethod.DOUBLE_GOODS_VALUE, {"base_value": Decimal(0)}),
        (CompensationMethod.FIXED, {"objects_in_one_item": 0}),
    ],
)
def test_compensation_validation(method, kwargs):
    with pytest.raises(ValidationFailed):
        enf.compensation_range(method, infringement_on=date(2026, 5, 1), **kwargs)


def test_infringement_count():
    assert enf.infringement_count(2, 3) == 6
    with pytest.raises(ValidationFailed):
        enf.infringement_count(0, 1)


def test_transitions_and_lawsuit_guard():
    sent = enf.claim_requirement(LE, LE, Forum.ARBITRAZH, frozenset({Remedy.COMPENSATION}), date(2026, 9, 1))
    with pytest.raises(TransitionNotAllowed):
        enf.check_transition(CaseStage.CLOSED, CaseStage.LAWSUIT, today=date(2026, 9, 2), requirement=sent)
    with pytest.raises(TransitionNotAllowed):
        enf.check_transition(CaseStage.CLAIM_SENT, CaseStage.LAWSUIT, today=date(2026, 9, 20), requirement=sent)
    enf.check_transition(
        CaseStage.CLAIM_SENT,
        CaseStage.LAWSUIT,
        today=date(2026, 9, 20),
        requirement=sent,
        claim_answered_with_refusal=True,
    )
    enf.check_transition(CaseStage.CLAIM_SENT, CaseStage.LAWSUIT, today=date(2026, 10, 2), requirement=sent)
    unsent = enf.claim_requirement(LE, LE, Forum.ARBITRAZH, frozenset({Remedy.COMPENSATION}))
    with pytest.raises(TransitionNotAllowed):
        enf.check_transition(CaseStage.EVIDENCE, CaseStage.LAWSUIT, today=date(2026, 9, 20), requirement=unsent)
    free = enf.claim_requirement(LE, LE, Forum.ARBITRAZH, frozenset({Remedy.INJUNCTION}))
    enf.check_transition(CaseStage.EVIDENCE, CaseStage.LAWSUIT, today=date(2026, 9, 20), requirement=free)


@given(st.dates(min_value=date(2025, 1, 1), max_value=date(2027, 12, 31)))
def test_earliest_suit_is_after_answer_term(sent):
    req = enf.claim_requirement(LE, LE, Forum.ARBITRAZH, frozenset({Remedy.DAMAGES}), sent)
    assert req.earliest_suit > req.answer_term.ends_on >= req.answer_term.nominal_end
    assert (req.earliest_suit - sent).days >= 31


@given(st.decimals(min_value=1, max_value=10**9, places=2), st.integers(1, 10), st.booleans())
def test_value_ranges_are_ordered(value, objects, good_faith):
    rng = enf.compensation_range(
        CompensationMethod.DOUBLE_GOODS_VALUE,
        infringement_on=date(2026, 6, 1),
        base_value=value,
        objects_in_one_item=objects,
        good_faith_entrepreneur=good_faith,
    )
    assert rng.minimum <= rng.maximum <= value * 2


def test_takedown_basis_switches_on_effective_date():
    assert enf.takedown_basis(date(2026, 10, 1)) == [enf.FZ_289_7_6]
    assert enf.takedown_basis(date(2026, 9, 30)) == [enf.PLATFORM_RULES]
