from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import Response

from ip_hub.api.deps import Attorney, ContainerDep, Reader, UowDep, Writer
from ip_hub.api.mappers import requirement_out
from ip_hub.api.schemas import (
    CaseCreate,
    CaseOut,
    CaseWithRequirement,
    ClaimRefusal,
    ClaimRequirementOut,
    ClaimSend,
    EvidenceOut,
    StageChange,
    TakedownCreate,
    TakedownOut,
    TakedownResolve,
)
from ip_hub.application import enforcement
from ip_hub.domain.enums import CaseStage
from ip_hub.infrastructure.db.models import EnforcementCase, Evidence, Takedown

router = APIRouter(prefix="/cases", tags=["enforcement"])


@router.post("", response_model=CaseOut, status_code=201)
async def create_case(body: CaseCreate, actor: Attorney, uow: UowDep) -> EnforcementCase:
    return await enforcement.create_case(uow, actor, enforcement.CaseInput(**body.model_dump()))


@router.get("", response_model=list[CaseOut])
async def list_cases(actor: Reader, uow: UowDep, stage: CaseStage | None = None) -> list[EnforcementCase]:
    return await enforcement.list_cases(uow, actor, stage)


@router.get("/{case_id}", response_model=CaseWithRequirement)
async def get_case(case_id: UUID, actor: Reader, uow: UowDep) -> CaseWithRequirement:
    case = await enforcement.get_case(uow, actor, case_id)
    return CaseWithRequirement(
        case=CaseOut.model_validate(case), requirement=requirement_out(await enforcement.requirement(uow, case))
    )


@router.post("/{case_id}/claim", response_model=ClaimRequirementOut)
async def send_claim(case_id: UUID, body: ClaimSend, actor: Attorney, uow: UowDep) -> ClaimRequirementOut:
    _, req = await enforcement.send_claim(uow, actor, case_id, body.sent_on, body.contract_days)
    return requirement_out(req)


@router.post("/{case_id}/claim/refusal", response_model=CaseOut)
async def claim_refusal(case_id: UUID, body: ClaimRefusal, actor: Writer, uow: UowDep) -> EnforcementCase:
    return await enforcement.record_refusal(uow, actor, case_id, body.received_on)


@router.post("/{case_id}/stage", response_model=CaseOut)
async def change_stage(case_id: UUID, body: StageChange, actor: Attorney, uow: UowDep) -> EnforcementCase:
    return await enforcement.move_stage(uow, actor, case_id, body.stage, body.compensation_claimed)


@router.post("/{case_id}/evidence", response_model=EvidenceOut, status_code=201)
async def upload_evidence(
    case_id: UUID,
    actor: Writer,
    uow: UowDep,
    container: ContainerDep,
    file: Annotated[UploadFile, File()],
    captured_on: Annotated[date, Form()],
    description: Annotated[str | None, Form(max_length=4000)] = None,
) -> Evidence:
    limit = container.settings.max_evidence_bytes
    content = await file.read(limit + 1)
    return await enforcement.add_evidence(
        uow,
        actor,
        container.store,
        case_id,
        filename=file.filename or "evidence",
        content_type=(file.content_type or "application/octet-stream").split(";")[0].strip(),
        content=content,
        captured_on=captured_on,
        description=description,
        max_bytes=limit,
    )


@router.get("/{case_id}/evidence", response_model=list[EvidenceOut])
async def list_evidence(case_id: UUID, actor: Reader, uow: UowDep) -> list[Evidence]:
    return await enforcement.list_evidence(uow, actor, case_id)


@router.get("/{case_id}/evidence/{evidence_id}/content")
async def download(case_id: UUID, evidence_id: UUID, actor: Reader, uow: UowDep, container: ContainerDep) -> Response:
    item, content = await enforcement.download_evidence(uow, actor, container.store, case_id, evidence_id)
    return Response(
        content,
        media_type=item.content_type,
        headers={"X-Content-SHA256": item.sha256, "Content-Disposition": "attachment"},
    )


@router.get("/{case_id}/manifest")
async def manifest(case_id: UUID, actor: Reader, uow: UowDep) -> dict[str, Any]:
    return await enforcement.manifest(uow, actor, case_id)


@router.post("/{case_id}/takedowns", response_model=TakedownOut, status_code=201)
async def create_takedown(case_id: UUID, body: TakedownCreate, actor: Writer, uow: UowDep) -> Takedown:
    return await enforcement.create_takedown(uow, actor, case_id, body.platform, str(body.url), body.sent_on)


@router.get("/{case_id}/takedowns", response_model=list[TakedownOut])
async def list_takedowns(case_id: UUID, actor: Reader, uow: UowDep) -> list[Takedown]:
    return await enforcement.list_takedowns(uow, actor, case_id)


@router.post("/{case_id}/takedowns/{takedown_id}", response_model=TakedownOut)
async def resolve_takedown(
    case_id: UUID, takedown_id: UUID, body: TakedownResolve, actor: Writer, uow: UowDep
) -> Takedown:
    return await enforcement.resolve_takedown(uow, actor, case_id, takedown_id, body.status, body.resolved_on)
