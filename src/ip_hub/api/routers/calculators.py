from fastapi import APIRouter

from ip_hub.api.mappers import period_out, quote_out, requirement_out, state_out, term_out
from ip_hub.api.schemas import (
    ClaimCheckRequest,
    ClaimRequirementOut,
    CompensationOut,
    CompensationRequest,
    MaintenanceCalcRequest,
    NiceClassIn,
    NonUseCalc,
    NonUseRiskOut,
    OfficeActionCalc,
    OfficeActionCalcOut,
    PatentFeeOut,
    PatentFeeRequest,
    RenewalCalcOut,
    RenewalCalcRequest,
    ScheduleOut,
    SimilarityOut,
    SimilarityRequest,
    TrademarkFeeOut,
    TrademarkFeeRequest,
)
from ip_hub.domain import enforcement, fees, patents, similarity, trademarks
from ip_hub.domain.enums import OfficeActionKind, RenewalPhase

router = APIRouter(prefix="/calc", tags=["calculators"])


def _classes(raw: list[NiceClassIn]) -> list[fees.NiceClass]:
    return [fees.NiceClass(c.number, c.items) for c in raw]


@router.post("/trademark-fees", response_model=TrademarkFeeOut)
async def trademark_fees(body: TrademarkFeeRequest) -> TrademarkFeeOut:
    classes = _classes(body.classes)
    filing = fees.trademark_filing(classes)
    registration = fees.trademark_registration(classes, collective=body.collective, paper=body.paper)
    if body.additional_term:
        filing, registration = fees.with_additional_term(filing), fees.with_additional_term(registration)
    return TrademarkFeeOut(
        filing=quote_out(filing), registration=quote_out(registration), total=filing.total + registration.total
    )


@router.post("/trademark-renewal", response_model=RenewalCalcOut)
async def trademark_renewal(body: RenewalCalcRequest) -> RenewalCalcOut:
    window = trademarks.renewal_window(body.expiry)
    phase = window.phase(body.filed_on)
    fee = None
    if phase in (RenewalPhase.OPEN, RenewalPhase.GRACE):
        fee = quote_out(
            fees.trademark_renewal(
                _classes(body.classes), collective=body.collective, paper=body.paper, grace=phase is RenewalPhase.GRACE
            )
        )
    return RenewalCalcOut(
        opens_on=window.opens_on,
        regular=term_out(window.regular),
        grace=term_out(window.grace),
        phase=phase.value,
        renewed_expiry=window.renewed_expiry if fee else None,
        fee=fee,
    )


@router.post("/patent-fees", response_model=PatentFeeOut)
async def patent_fees(body: PatentFeeRequest) -> PatentFeeOut:
    filing = fees.patent_filing(
        body.kind,
        claims=body.claims,
        independent_claims=body.independent_claims,
        designs=body.designs,
        reduction=body.reduction,
    )
    grant = fees.patent_grant(reduction=body.reduction, paper=body.paper)
    return PatentFeeOut(filing=quote_out(filing), grant=quote_out(grant), total=filing.total + grant.total)


@router.post("/patent-maintenance", response_model=ScheduleOut)
async def patent_maintenance(body: MaintenanceCalcRequest) -> ScheduleOut:
    expires_on = patents.term_end(
        body.kind, body.filing_date, design_renewals=body.design_renewals, extension_months=body.extension_months
    )
    open_from = (
        patents.open_license_start_year(body.filing_date, body.open_license_published_on)
        if body.open_license_published_on
        else None
    )
    schedule = patents.maintenance_schedule(
        body.kind,
        body.filing_date,
        expires_on=expires_on,
        paid_through_year=body.paid_through_year,
        open_license_from_year=open_from,
    )
    state = patents.patent_state(
        body.kind,
        body.filing_date,
        body.on or body.filing_date,
        expires_on=expires_on,
        paid_through_year=body.paid_through_year,
        open_license_from_year=open_from,
    )
    return ScheduleOut(state=state_out(state), periods=[period_out(p) for p in schedule])


@router.post("/compensation", response_model=CompensationOut)
async def compensation(body: CompensationRequest) -> CompensationOut:
    rng = enforcement.compensation_range(
        body.method,
        infringement_on=body.infringement_on,
        base_value=body.base_value,
        objects_in_one_item=body.objects_in_one_item,
        good_faith_entrepreneur=body.good_faith_entrepreneur,
    )
    return CompensationOut(
        method=rng.method,
        minimum=rng.minimum,
        maximum=rng.maximum,
        minimum_exclusive=rng.minimum_exclusive,
        infringements=enforcement.infringement_count(body.objects, body.methods_of_use),
        basis=[*rng.basis, enforcement.ART_1252_1_1],
        warnings=list(rng.warnings),
    )


@router.post("/claim-requirement", response_model=ClaimRequirementOut)
async def claim_requirement(body: ClaimCheckRequest) -> ClaimRequirementOut:
    return requirement_out(
        enforcement.claim_requirement(
            body.holder, body.infringer, body.forum, frozenset(body.remedies), body.claim_sent_on, body.contract_days
        )
    )


@router.post("/office-action-term", response_model=OfficeActionCalcOut)
async def office_action_term(body: OfficeActionCalc) -> OfficeActionCalcOut:
    result = trademarks.office_action_term(
        body.kind,
        body.sent_on,
        copies_requested_on=body.copies_requested_on,
        copies_sent_on=body.copies_sent_on,
        extension_months=body.extension_months,
    )
    fee = None
    if body.kind is OfficeActionKind.REQUEST_FOR_MATERIALS and body.extension_months:
        fee = quote_out(fees.trademark_extension(body.extension_months))
    return OfficeActionCalcOut(
        response=term_out(result.response), max_extension_months=result.max_extension_months, extension_fee=fee
    )


@router.post("/non-use", response_model=NonUseRiskOut)
async def non_use(body: NonUseCalc) -> NonUseRiskOut:
    exposure = trademarks.non_use_exposure(body.registration_date, body.last_use, body.on)
    return NonUseRiskOut(
        proposal_allowed_from=exposure.proposal_allowed_from,
        vulnerable_from=exposure.vulnerable_from,
        vulnerable_now=exposure.vulnerable_now,
        days_until_vulnerable=exposure.days_until_vulnerable,
        classes_without_recent_use=[],
        basis=list(exposure.basis),
    )


@router.post("/similarity", response_model=SimilarityOut)
async def similarity_check(body: SimilarityRequest) -> SimilarityOut:
    score = similarity.compare(
        body.mark, body.candidate, frozenset(body.mark_classes), frozenset(body.candidate_classes)
    )
    return SimilarityOut(
        textual=score.textual,
        phonetic=score.phonetic,
        classes=score.classes,
        score=score.score,
        severity=score.severity,
        notice=score.notice,
    )
