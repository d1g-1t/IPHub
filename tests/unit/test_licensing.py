from datetime import date

from ip_hub.domain.enums import PartyKind, RoyaltyKind, Severity
from ip_hub.domain.licensing import LicensedObject, LicenseParty, LicenseTerms, review_license

ACME = LicenseParty("ООО «Ромашка-Тест»", PartyKind.LEGAL_ENTITY)
BETA = LicenseParty("ООО «Василёк-Тест»", PartyKind.LEGAL_ENTITY)
MARK = LicensedObject("TRADEMARK", "9000001", date(2031, 1, 1), frozenset({25, 35}), renewable=True)
PATENT = LicensedObject("PATENT", "9999001", date(2040, 1, 1))


def codes(review):
    return {f.code for f in review.findings}


def make(**overrides):
    params = {
        "licensor": ACME,
        "licensee": BETA,
        "objects": (MARK,),
        "concluded_on": date(2026, 2, 1),
        "territory": "Российская Федерация",
        "ends_on": date(2029, 2, 1),
        "methods_of_use": ("на товарах",),
        "licensed_classes": frozenset({25}),
        "quality_control": True,
    }
    params.update(overrides)
    return LicenseTerms(**params)


def test_clean_license_needs_only_registration():
    review = review_license(make())
    assert codes(review) == {"REGISTRATION_REQUIRED"}
    assert review.concluded
    assert review.registration_fee.total == 15000
    assert review.effective_end == date(2029, 2, 1)


def test_defaults_for_territory_and_term():
    review = review_license(make(territory=None, ends_on=None, quality_control=False))
    assert {"DEFAULT_TERRITORY", "DEFAULT_TERM", "QUALITY_CONTROL", "RENEWAL_REQUIRED"} <= codes(review)
    assert review.effective_territory == "вся территория Российской Федерации"
    assert review.effective_end == date(2031, 2, 1)


def test_blockers():
    review = review_license(
        make(written=False, methods_of_use=(), licensed_classes=frozenset({9}), royalty_terms_specified=False)
    )
    assert {"NOT_WRITTEN", "NO_METHODS", "GOODS_OUTSIDE_REGISTRATION", "NO_ROYALTY_TERMS"} <= codes(review)
    assert not review.concluded
    assert all(f.basis for f in review.findings)


def test_missing_goods_and_number():
    review = review_license(
        make(licensed_classes=frozenset(), objects=(LicensedObject("TRADEMARK", None, date(2031, 1, 1)),))
    )
    assert {"NO_GOODS", "NO_DOCUMENT_NUMBER"} <= codes(review)


def test_term_beyond_right_and_end_before_start():
    review = review_license(make(ends_on=date(2035, 1, 1)))
    assert "RENEWAL_REQUIRED" in codes(review)
    assert review.effective_end == date(2035, 1, 1)
    capped = review_license(make(objects=(PATENT,), licensed_classes=frozenset(), ends_on=date(2045, 1, 1)))
    assert "TERM_EXCEEDS_RIGHT" in codes(capped)
    assert capped.effective_end == date(2040, 1, 1)
    assert "END_BEFORE_START" in codes(review_license(make(ends_on=date(2025, 1, 1))))


def test_gratuitous_exclusive_worldwide_between_companies():
    review = review_license(
        make(
            objects=(PATENT,),
            licensed_classes=frozenset(),
            royalty=RoyaltyKind.NONE,
            exclusive=True,
            worldwide=True,
            ends_on=None,
        )
    )
    assert "GRATUITOUS_EXCLUSIVE" in codes(review)
    assert review.effective_territory == "весь мир"
    assert review.registration_fee.lines[0].code == "3.1"
    citizen = LicenseParty("Тестов Т. Т.", PartyKind.CITIZEN, commercial=False)
    ok = review_license(
        make(
            licensor=citizen, objects=(PATENT,), royalty=RoyaltyKind.NONE, exclusive=True, worldwide=True, ends_on=None
        )
    )
    assert "GRATUITOUS_EXCLUSIVE" not in codes(ok)


def test_no_subject():
    review = review_license(make(objects=(), licensed_classes=frozenset()))
    assert "NO_SUBJECT" in codes(review)
    assert review.registration_fee.total == 0
    assert any(f.severity is Severity.BLOCKER for f in review.findings)
