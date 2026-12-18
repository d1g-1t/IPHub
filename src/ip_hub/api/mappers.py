from ip_hub.api.schemas import (
    ClaimRequirementOut,
    FeeLineOut,
    FeeQuoteOut,
    LicenseReviewOut,
    PatentStateOut,
    PeriodOut,
    TermOut,
)
from ip_hub.domain.enforcement import ClaimRequirement
from ip_hub.domain.fees import FeeQuote
from ip_hub.domain.licensing import LicenseReview
from ip_hub.domain.patents import MaintenancePeriod, PatentState
from ip_hub.domain.terms import Term


def term_out(term: Term) -> TermOut:
    return TermOut(
        trigger=term.trigger,
        nominal_end=term.nominal_end,
        ends_on=term.ends_on,
        shifted=term.shifted,
        provisional=term.provisional,
        basis=list(term.basis),
    )


def quote_out(quote: FeeQuote) -> FeeQuoteOut:
    return FeeQuoteOut(
        lines=[FeeLineOut(code=line.code, title=line.title, amount=line.amount) for line in quote.lines],
        total=quote.total,
        basis=list(quote.basis),
    )


def period_out(period: MaintenancePeriod) -> PeriodOut:
    return PeriodOut(
        first_year=period.first_year,
        last_year=period.last_year,
        opens_on=period.opens_on,
        due=term_out(period.due),
        grace=term_out(period.grace),
        fee=quote_out(period.quote),
        grace_fee=quote_out(period.grace_quote),
        paid=period.paid,
    )


def state_out(state: PatentState) -> PatentStateOut:
    return PatentStateOut(
        status=state.status.value,
        expires_on=state.expires_on,
        next_period=period_out(state.next_period) if state.next_period else None,
        restoration_until=term_out(state.restoration_until) if state.restoration_until else None,
        basis=list(state.basis),
    )


def review_out(review: LicenseReview) -> LicenseReviewOut:
    return LicenseReviewOut(
        concluded=review.concluded,
        findings=[
            {"severity": f.severity.value, "code": f.code, "message": f.message, "basis": f.basis}
            for f in review.findings
        ],
        effective_territory=review.effective_territory,
        effective_end=review.effective_end,
        registration_fee=quote_out(review.registration_fee),
    )


def requirement_out(req: ClaimRequirement) -> ClaimRequirementOut:
    return ClaimRequirementOut(
        required=req.required,
        answer_term=term_out(req.answer_term) if req.answer_term else None,
        earliest_suit=req.earliest_suit,
        basis=list(req.basis),
    )
