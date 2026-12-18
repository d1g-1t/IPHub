from uuid import UUID

from fastapi import APIRouter

from ip_hub.api.deps import Attorney, Reader, UowDep, Writer
from ip_hub.api.mappers import period_out, quote_out, state_out
from ip_hub.api.schemas import PatentCreate, PatentOut, PaymentCreate, PaymentOut, PaymentResultOut, ScheduleOut
from ip_hub.application import docket, portfolio
from ip_hub.infrastructure.db.models import Patent, PatentPayment

router = APIRouter(prefix="/patents", tags=["patents"])


@router.post("", response_model=PatentOut, status_code=201)
async def create_patent(body: PatentCreate, actor: Writer, uow: UowDep) -> Patent:
    return await portfolio.create_patent(uow, actor, **body.model_dump())


@router.get("", response_model=list[PatentOut])
async def list_patents(actor: Reader, uow: UowDep) -> list[Patent]:
    return await portfolio.list_patents(uow, actor)


@router.get("/{patent_id}", response_model=PatentOut)
async def get_patent(patent_id: UUID, actor: Reader, uow: UowDep) -> Patent:
    return await uow.owned(actor, Patent, patent_id, "Патент")


@router.get("/{patent_id}/maintenance", response_model=ScheduleOut)
async def maintenance(patent_id: UUID, actor: Reader, uow: UowDep) -> ScheduleOut:
    patent = await uow.owned(actor, Patent, patent_id, "Патент")
    state = docket.patent_state(patent, uow.today())
    return ScheduleOut(state=state_out(state), periods=[period_out(p) for p in portfolio.schedule_of(patent)])


@router.post("/{patent_id}/payments", response_model=PaymentResultOut, status_code=201)
async def pay(patent_id: UUID, body: PaymentCreate, actor: Attorney, uow: UowDep) -> PaymentResultOut:
    result = await portfolio.record_payment(uow, actor, patent_id, body.first_year, body.paid_on, body.restoration)
    return PaymentResultOut(
        payment=PaymentOut.model_validate(result.payment), fee=quote_out(result.quote), state=state_out(result.state)
    )


@router.get("/{patent_id}/payments", response_model=list[PaymentOut])
async def payments(patent_id: UUID, actor: Reader, uow: UowDep) -> list[PatentPayment]:
    return await portfolio.list_payments(uow, actor, patent_id)
