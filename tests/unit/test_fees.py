import pytest
from hypothesis import given
from hypothesis import strategies as st

from ip_hub.domain import fees
from ip_hub.domain.enums import FeeReduction, PatentKind
from ip_hub.domain.errors import ValidationFailed

N = fees.NiceClass


def test_trademark_filing_single_class():
    quote = fees.trademark_filing([N(25, 5)])
    assert [(line.code, line.amount) for line in quote.lines] == [("2.1", 4000), ("2.4", 13000)]
    assert quote.total == 17000


def test_trademark_filing_items_over_ten_and_extra_classes():
    quote = fees.trademark_filing([N(25, 12), N(35, 10), N(9, 1)])
    assert quote.lines[0].amount == 4000 + 2000
    assert quote.lines[1].amount == 13000 + 2 * 2500 + 2 * 500


def test_registration_and_paper():
    assert fees.trademark_registration([N(i, 1) for i in range(1, 8)]).total == 18000 + 2 * 2000
    quote = fees.trademark_registration([N(1, 1)], collective=True, paper=True)
    assert [line.code for line in quote.lines] == ["2.12", "2.14"]
    assert quote.total == 25000


def test_renewal_variants():
    assert fees.trademark_renewal([N(3, 11)]).total == 22500
    grace = fees.trademark_renewal([N(3, 1)], paper=True, grace=True)
    assert grace.total == 22000 + 3000 + 3000
    assert fees.trademark_renewal([N(i, 1) for i in range(1, 7)], collective=True).total == 32000


def test_duplicate_and_invalid_classes_rejected():
    with pytest.raises(ValidationFailed):
        fees.trademark_filing([N(3, 1), N(3, 2)])
    with pytest.raises(ValidationFailed):
        fees.trademark_filing([])
    with pytest.raises(ValidationFailed):
        N(46, 1)
    with pytest.raises(ValidationFailed):
        N(1, 0)


def test_additional_term_doubles_only_listed_codes():
    quote = fees.with_additional_term(fees.trademark_registration([N(1, 1)], paper=True))
    assert quote.lines[0].amount == 36000
    assert quote.lines[1].amount == 3000
    patent = fees.with_additional_term(fees.patent_grant())
    assert patent.total == 20000
    assert fees.PATENT_ADDITIONAL_TERM in patent.basis


def test_extension_and_objection():
    assert fees.trademark_extension(4).total == 12000
    with pytest.raises(ValidationFailed):
        fees.trademark_extension(7)
    assert fees.trademark_objection("2.28.4").total == 14000
    with pytest.raises(ValidationFailed):
        fees.trademark_objection("9.9")


@pytest.mark.parametrize(
    ("kind", "kwargs", "full", "sme"),
    [
        (
            PatentKind.INVENTION,
            {"claims": 12, "independent_claims": 2},
            4000 + 2000 + 14000 + 10000,
            1400 + 700 + 4900 + 3500,
        ),
        (PatentKind.UTILITY_MODEL, {"claims": 3}, 2000 + 3000, 700 + 1050),
        (PatentKind.INDUSTRIAL_DESIGN, {"designs": 2}, 3000 + 5500, 1050 + 1505),
    ],
)
def test_patent_filing_full_and_reduced(kind, kwargs, full, sme):
    assert fees.patent_filing(kind, **kwargs).total == full
    reduced = fees.patent_filing(kind, reduction=FeeReduction.SMALL_BUSINESS, **kwargs)
    assert reduced.total == sme
    assert fees.APPENDIX_2 in reduced.basis


def test_patent_filing_rejects_bad_counts():
    with pytest.raises(ValidationFailed):
        fees.patent_filing(PatentKind.INVENTION, claims=1, independent_claims=2)


def test_grant_reduced_and_paper():
    assert fees.patent_grant(reduction=FeeReduction.AUTHOR_PRIVILEGED, paper=True).total == 4000


def test_annual_fee_codes_and_limits():
    assert fees.annual_fee_code(PatentKind.INVENTION, 6) == "1.20.1.1"
    assert fees.annual_fee_code(PatentKind.UTILITY_MODEL, 10) == "1.20.2.5"
    assert fees.annual_fee(PatentKind.INVENTION, 25) == 27000
    with pytest.raises(ValidationFailed):
        fees.annual_fee(PatentKind.UTILITY_MODEL, 11)
    with pytest.raises(ValidationFailed):
        fees.annual_fee(PatentKind.INVENTION, 5)


def test_maintenance_period_grace_and_open_license():
    assert fees.maintenance_period(PatentKind.INVENTION, 6).total == 3000 + 4000 + 4000 + 6000 + 6000
    grace = fees.maintenance_period(PatentKind.INVENTION, 6, grace=True)
    assert grace.total == 34500
    half = fees.maintenance_period(PatentKind.INVENTION, 11, open_license_from_year=13)
    assert half.total == 8000 + 8000 + 5500 + 5500 + 7000
    with pytest.raises(ValidationFailed):
        fees.maintenance_period(PatentKind.INVENTION, 7)


def test_restoration_quote():
    quote = fees.patent_restoration(PatentKind.INVENTION, 13, 11)
    assert quote.lines[0].code == "1.21"
    assert quote.lines[0].amount == 27500
    assert len(quote.lines) == 6


def test_disposal_registration():
    assert fees.disposal_registration(trademarks=3, patents=0).total == 41000
    both = fees.disposal_registration(trademarks=1, patents=2, alienation=True, paper=True)
    assert [(line.code, line.amount) for line in both.lines] == [("3.11", 18000), ("3.2", 9000)]
    with pytest.raises(ValidationFailed):
        fees.disposal_registration(trademarks=0, patents=0)


def test_quote_addition_merges_basis():
    total = fees.trademark_filing([N(1, 1)]) + fees.trademark_registration([N(1, 1)])
    assert total.total == 35000
    assert len(total.basis) == len(set(total.basis))


classes_strategy = st.lists(
    st.tuples(st.integers(1, 45), st.integers(1, 40)), min_size=1, max_size=45, unique_by=lambda t: t[0]
)


@given(classes_strategy)
def test_filing_fee_formula(raw):
    classes = [N(n, i) for n, i in raw]
    quote = fees.trademark_filing(classes)
    excess = sum(max(0, i - 10) for _, i in raw)
    assert quote.total == 4000 + 1000 * (len(raw) - 1) + 13000 + 2500 * (len(raw) - 1) + 500 * excess
    assert fees.with_additional_term(quote).total == 2 * quote.total


@given(classes_strategy, st.booleans(), st.booleans())
def test_renewal_monotonic_in_classes(raw, paper, grace):
    classes = [N(n, i) for n, i in raw]
    base = fees.trademark_renewal(classes, paper=paper, grace=grace).total
    assert base >= 22000
    if len(raw) < 45:
        extra = next(n for n in range(1, 46) if n not in {c for c, _ in raw})
        assert fees.trademark_renewal([*classes, N(extra, 1)], paper=paper, grace=grace).total >= base


@given(
    st.sampled_from([PatentKind.INVENTION, PatentKind.INDUSTRIAL_DESIGN]),
    st.sampled_from([6, 11, 16, 21]),
    st.none() | st.integers(1, 30),
)
def test_maintenance_grace_is_one_and_half(kind, first, open_from):
    regular = fees.maintenance_period(kind, first, open_license_from_year=open_from)
    grace = fees.maintenance_period(kind, first, grace=True, open_license_from_year=open_from)
    assert abs(grace.total - regular.total * 1.5) <= 5
    assert regular.total <= fees.maintenance_period(kind, first).total


@given(st.sampled_from(list(FeeReduction)), st.integers(1, 40), st.integers(1, 5))
def test_reductions_never_exceed_full(reduction, claims, independent):
    independent = min(independent, claims)
    full = fees.patent_filing(PatentKind.INVENTION, claims=claims, independent_claims=independent)
    reduced = fees.patent_filing(
        PatentKind.INVENTION, claims=claims, independent_claims=independent, reduction=reduction
    )
    assert reduced.total <= full.total
