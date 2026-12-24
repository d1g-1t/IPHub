from uuid import UUID

from fastapi import APIRouter

from ip_hub.api.deps import Attorney, Reader, UowDep, Writer
from ip_hub.api.mappers import quote_out, term_out
from ip_hub.api.schemas import (
    LicenseOut,
    NonUseProposalIn,
    NonUseProposalOut,
    NonUseRiskOut,
    OfficeActionAnswer,
    OfficeActionCreate,
    OfficeActionOut,
    PartyCreate,
    PartyOut,
    RegisterTrademark,
    RenewalOut,
    RenewalRequest,
    StatusChange,
    TimelineEvent,
    TrademarkCreate,
    TrademarkOut,
    UseEvidenceCreate,
    UseEvidenceOut,
)
from ip_hub.application import licensing, portfolio
from ip_hub.domain.enums import TrademarkStatus
from ip_hub.domain.fees import NiceClass
from ip_hub.infrastructure.db.models import License, OfficeAction, Party, Trademark, UseEvidence

router = APIRouter()


@router.post("/parties", response_model=PartyOut, status_code=201, tags=["parties"])
async def create_party(body: PartyCreate, actor: Writer, uow: UowDep) -> Party:
    return await portfolio.create_party(uow, actor, body.name, body.kind, body.commercial, body.inn, body.ogrn)


@router.get("/parties", response_model=list[PartyOut], tags=["parties"])
async def list_parties(actor: Reader, uow: UowDep) -> list[Party]:
    return await portfolio.list_parties(uow, actor)


@router.post("/trademarks", response_model=TrademarkOut, status_code=201, tags=["trademarks"])
async def create_trademark(body: TrademarkCreate, actor: Writer, uow: UowDep) -> Trademark:
    return await portfolio.create_trademark(
        uow,
        actor,
        owner_id=body.owner_id,
        designation=body.designation,
        form=body.form,
        classes=[NiceClass(c.number, c.items) for c in body.classes],
        filing_date=body.filing_date,
        application_number=body.application_number,
        collective=body.collective,
    )


@router.get("/trademarks", response_model=list[TrademarkOut], tags=["trademarks"])
async def list_trademarks(actor: Reader, uow: UowDep, status: TrademarkStatus | None = None) -> list[Trademark]:
    return await portfolio.list_trademarks(uow, actor, status)


@router.get("/trademarks/{trademark_id}", response_model=TrademarkOut, tags=["trademarks"])
async def get_trademark(trademark_id: UUID, actor: Reader, uow: UowDep) -> Trademark:
    return await uow.owned(actor, Trademark, trademark_id, "Товарный знак")


@router.post("/trademarks/{trademark_id}/registration", response_model=TrademarkOut, tags=["trademarks"])
async def register(trademark_id: UUID, body: RegisterTrademark, actor: Attorney, uow: UowDep) -> Trademark:
    return await portfolio.register_trademark(
        uow,
        actor,
        trademark_id,
        registration_number=body.registration_number,
        registration_date=body.registration_date,
        publication_date=body.publication_date,
    )


@router.post("/trademarks/{trademark_id}/status", response_model=TrademarkOut, tags=["trademarks"])
async def change_status(trademark_id: UUID, body: StatusChange, actor: Attorney, uow: UowDep) -> Trademark:
    return await portfolio.change_trademark_status(uow, actor, trademark_id, body.status, body.reason)


@router.post("/trademarks/{trademark_id}/renewals", response_model=RenewalOut, tags=["trademarks"])
async def renew(trademark_id: UUID, body: RenewalRequest, actor: Attorney, uow: UowDep) -> RenewalOut:
    result = await portfolio.renew_trademark(uow, actor, trademark_id, body.filed_on, body.paper)
    return RenewalOut(
        trademark=TrademarkOut.model_validate(result.trademark), phase=result.phase.value, fee=quote_out(result.fee)
    )


@router.post(
    "/trademarks/{trademark_id}/office-actions", response_model=OfficeActionOut, status_code=201, tags=["trademarks"]
)
async def add_office_action(trademark_id: UUID, body: OfficeActionCreate, actor: Writer, uow: UowDep) -> OfficeAction:
    return await portfolio.add_office_action(
        uow,
        actor,
        trademark_id,
        kind=body.kind,
        sent_on=body.sent_on,
        copies_requested_on=body.copies_requested_on,
        copies_sent_on=body.copies_sent_on,
        extension_months=body.extension_months,
    )


@router.get("/trademarks/{trademark_id}/office-actions", response_model=list[OfficeActionOut], tags=["trademarks"])
async def list_office_actions(trademark_id: UUID, actor: Reader, uow: UowDep) -> list[OfficeAction]:
    return await portfolio.list_office_actions(uow, actor, trademark_id)


@router.post(
    "/trademarks/{trademark_id}/office-actions/{action_id}/answer", response_model=OfficeActionOut, tags=["trademarks"]
)
async def answer_office_action(
    trademark_id: UUID, action_id: UUID, body: OfficeActionAnswer, actor: Writer, uow: UowDep
) -> OfficeAction:
    return await portfolio.respond_office_action(uow, actor, trademark_id, action_id, body.responded_on)


@router.post(
    "/trademarks/{trademark_id}/use-evidence", response_model=UseEvidenceOut, status_code=201, tags=["trademarks"]
)
async def add_use(trademark_id: UUID, body: UseEvidenceCreate, actor: Writer, uow: UowDep) -> UseEvidence:
    return await portfolio.add_use_evidence(uow, actor, trademark_id, body.used_on, body.nice_class, body.description)


@router.get("/trademarks/{trademark_id}/non-use-risk", response_model=NonUseRiskOut, tags=["trademarks"])
async def non_use_risk(trademark_id: UUID, actor: Reader, uow: UowDep) -> NonUseRiskOut:
    risk = await portfolio.non_use_risk(uow, actor, trademark_id)
    return NonUseRiskOut(
        proposal_allowed_from=risk.exposure.proposal_allowed_from,
        vulnerable_from=risk.exposure.vulnerable_from,
        vulnerable_now=risk.exposure.vulnerable_now,
        days_until_vulnerable=risk.exposure.days_until_vulnerable,
        classes_without_recent_use=risk.unused_classes,
        basis=list(risk.exposure.basis),
    )


@router.post(
    "/trademarks/{trademark_id}/non-use-proposals",
    response_model=NonUseProposalOut,
    status_code=201,
    tags=["trademarks"],
)
async def non_use_proposal(trademark_id: UUID, body: NonUseProposalIn, actor: Writer, uow: UowDep) -> NonUseProposalOut:
    timeline, deadline = await portfolio.receive_non_use_proposal(uow, actor, trademark_id, body.sent_on, body.sender)
    return NonUseProposalOut(
        reply_until=term_out(timeline.reply_until),
        lawsuit_until=term_out(timeline.lawsuit_until),
        next_proposal_from=timeline.next_proposal_from,
        deadline_id=deadline.id,
    )


@router.get("/trademarks/{trademark_id}/timeline", response_model=list[TimelineEvent], tags=["trademarks"])
async def timeline(trademark_id: UUID, actor: Reader, uow: UowDep) -> list[dict[str, object]]:
    return await portfolio.trademark_timeline(uow, actor, trademark_id)


@router.get("/trademarks/{trademark_id}/licenses", response_model=list[LicenseOut], tags=["trademarks"])
async def trademark_licenses(trademark_id: UUID, actor: Reader, uow: UowDep) -> list[License]:
    await uow.owned(actor, Trademark, trademark_id, "Товарный знак")
    return await licensing.licenses_for_object(uow, actor, trademark_id)
