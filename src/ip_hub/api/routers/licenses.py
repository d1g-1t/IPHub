from uuid import UUID

from fastapi import APIRouter

from ip_hub.api.deps import Attorney, Reader, UowDep, Writer
from ip_hub.api.mappers import review_out
from ip_hub.api.schemas import LicenseCreate, LicenseCreated, LicenseOut, LicenseRegister, LicenseReviewOut, Reason
from ip_hub.application import licensing
from ip_hub.infrastructure.db.models import License

router = APIRouter(prefix="/licenses", tags=["licenses"])


@router.post("/check", response_model=LicenseReviewOut)
async def check(body: LicenseCreate, actor: Reader, uow: UowDep) -> LicenseReviewOut:
    return review_out(await licensing.preview(uow, actor, body.model_dump()))


@router.post("", response_model=LicenseCreated, status_code=201)
async def create(body: LicenseCreate, actor: Writer, uow: UowDep) -> LicenseCreated:
    record, review = await licensing.create_license(uow, actor, body.model_dump())
    return LicenseCreated(license=LicenseOut.model_validate(record), review=review_out(review))


@router.get("", response_model=list[LicenseOut])
async def list_licenses(actor: Reader, uow: UowDep) -> list[License]:
    return await licensing.list_licenses(uow, actor)


@router.get("/{license_id}", response_model=LicenseOut)
async def get_license(license_id: UUID, actor: Reader, uow: UowDep) -> License:
    return await licensing.get_license(uow, actor, license_id)


@router.post("/{license_id}/registration", response_model=LicenseOut)
async def register(license_id: UUID, body: LicenseRegister, actor: Attorney, uow: UowDep) -> License:
    return await licensing.register_license(uow, actor, license_id, body.registration_number, body.registered_on)


@router.post("/{license_id}/termination", response_model=LicenseOut)
async def terminate(license_id: UUID, body: Reason, actor: Attorney, uow: UowDep) -> License:
    return await licensing.terminate_license(uow, actor, license_id, body.reason)
