from dataclasses import asdict
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import select

from ip_hub.application import docket
from ip_hub.application.context import Actor, UnitOfWork
from ip_hub.domain import patents as patent_rules
from ip_hub.domain.enums import DeadlineKind, LicenseStatus, PartyKind, PatentKind, RoyaltyKind, TrademarkStatus
from ip_hub.domain.errors import NotFound, TransitionNotAllowed, ValidationFailed
from ip_hub.domain.licensing import LicensedObject, LicenseParty, LicenseReview, LicenseTerms, review_license
from ip_hub.domain.terms import fixed_date_term
from ip_hub.infrastructure.db.models import License, LicenseObject, Party, Patent, Trademark

LICENSE_KINDS = frozenset({DeadlineKind.LICENSE_EXPIRY})
LICENSABLE = frozenset({TrademarkStatus.REGISTERED.value})


def party_of(party: Party) -> LicenseParty:
    return LicenseParty(party.name, PartyKind(party.kind), party.commercial)


async def _objects(
    uow: UnitOfWork, actor: Actor, trademark_ids: list[UUID], patent_ids: list[UUID]
) -> tuple[list[Trademark], list[Patent], list[LicensedObject]]:
    trademarks = [await uow.owned(actor, Trademark, i, "Товарный знак") for i in trademark_ids]
    patents = [await uow.owned(actor, Patent, i, "Патент") for i in patent_ids]
    objects: list[LicensedObject] = []
    for tm in trademarks:
        if tm.status not in LICENSABLE or tm.expiry_date is None:
            raise ValidationFailed(f"Знак «{tm.designation}» не зарегистрирован — предоставить право по нему нельзя")
        objects.append(
            LicensedObject(
                "TRADEMARK", tm.registration_number, tm.expiry_date, frozenset(c["number"] for c in tm.classes)
            )
        )
    for patent in patents:
        if patent.grant_date is None:
            raise ValidationFailed(f"По заявке «{patent.title}» патент ещё не выдан")
        renewable = (
            patent.kind == PatentKind.INDUSTRIAL_DESIGN and patent.design_renewals < patent_rules.MAX_DESIGN_RENEWALS
        )
        objects.append(
            LicensedObject("PATENT", patent.patent_number, docket.patent_expiry(patent), renewable=renewable)
        )
    return trademarks, patents, objects


def findings_json(review: LicenseReview) -> list[dict[str, Any]]:
    return [asdict(f) for f in review.findings]


async def preview(uow: UnitOfWork, actor: Actor, data: dict[str, Any]) -> LicenseReview:
    _, _, terms = await _build(uow, actor, data)
    return review_license(terms)


async def _build(
    uow: UnitOfWork, actor: Actor, data: dict[str, Any]
) -> tuple[list[Trademark], list[Patent], LicenseTerms]:
    licensor = await uow.owned(actor, Party, data["licensor_id"], "Лицензиар")
    licensee = await uow.owned(actor, Party, data["licensee_id"], "Лицензиат")
    if licensor.id == licensee.id:
        raise ValidationFailed("Лицензиар и лицензиат совпадают")
    trademarks, patents, objects = await _objects(uow, actor, data["trademark_ids"], data["patent_ids"])
    for owner in {o.owner_id for o in [*trademarks, *patents]}:
        if owner != licensor.id:
            raise ValidationFailed("Лицензиар должен быть правообладателем всех объектов договора")
    terms = LicenseTerms(
        licensor=party_of(licensor),
        licensee=party_of(licensee),
        objects=tuple(objects),
        concluded_on=data["concluded_on"],
        written=data["written"],
        exclusive=data["exclusive"],
        territory=data["territory"],
        worldwide=data["worldwide"],
        ends_on=data["ends_on"],
        royalty=RoyaltyKind(data["royalty"]),
        royalty_terms_specified=data["royalty_terms_specified"],
        methods_of_use=tuple(data["methods_of_use"]),
        licensed_classes=frozenset(data["licensed_classes"]),
        quality_control=data["quality_control"],
    )
    return trademarks, patents, terms


def _plain(data: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for key, value in data.items():
        if isinstance(value, date):
            out[key] = value.isoformat()
        elif isinstance(value, list):
            out[key] = [str(v) if isinstance(v, UUID) else v for v in value]
        elif isinstance(value, UUID):
            out[key] = str(value)
        else:
            out[key] = value
    return out


async def create_license(uow: UnitOfWork, actor: Actor, data: dict[str, Any]) -> tuple[License, LicenseReview]:
    trademarks, patents, terms = await _build(uow, actor, data)
    review = review_license(terms)
    record = License(
        org_id=actor.org_id,
        licensor_id=data["licensor_id"],
        licensee_id=data["licensee_id"],
        status=LicenseStatus.SIGNED.value if review.concluded else LicenseStatus.DRAFT.value,
        terms=_plain(data),
        findings=findings_json(review),
        effective_end=review.effective_end,
    )
    uow.session.add(record)
    await uow.session.flush()
    for tm in trademarks:
        uow.session.add(LicenseObject(license_id=record.id, trademark_id=tm.id))
    for patent in patents:
        uow.session.add(LicenseObject(license_id=record.id, patent_id=patent.id))
    await uow.session.flush()
    await _sync(uow, record)
    await uow.record(actor, "license.created", record.id, {"status": record.status, "blockers": not review.concluded})
    return record, review


async def _sync(uow: UnitOfWork, record: License) -> None:
    planned = []
    if record.status == LicenseStatus.REGISTERED:
        planned.append(
            docket.Planned(
                DeadlineKind.LICENSE_EXPIRY, "Окончание лицензионного договора", fixed_date_term(record.effective_end)
            )
        )
    await docket.replace(uow, record.org_id, "license", record.id, planned, LICENSE_KINDS)


async def list_licenses(uow: UnitOfWork, actor: Actor) -> list[License]:
    return await uow.all(select(License).where(License.org_id == actor.org_id).order_by(License.created_at))


async def get_license(uow: UnitOfWork, actor: Actor, license_id: UUID) -> License:
    return await uow.owned(actor, License, license_id, "Лицензионный договор")


async def register_license(
    uow: UnitOfWork, actor: Actor, license_id: UUID, registration_number: str, registered_on: date
) -> License:
    record = await get_license(uow, actor, license_id)
    if record.status != LicenseStatus.SIGNED:
        raise TransitionNotAllowed("Регистрировать можно только подписанный договор без блокирующих замечаний")
    if registered_on < date.fromisoformat(record.terms["concluded_on"]):
        raise ValidationFailed("Дата регистрации раньше даты заключения договора")
    record.status = LicenseStatus.REGISTERED.value
    record.registration_number = registration_number
    record.registered_on = registered_on
    await _sync(uow, record)
    await uow.record(actor, "license.registered", record.id, {"number": registration_number})
    return record


async def terminate_license(uow: UnitOfWork, actor: Actor, license_id: UUID, reason: str) -> License:
    record = await get_license(uow, actor, license_id)
    if record.status == LicenseStatus.TERMINATED:
        raise TransitionNotAllowed("Договор уже прекращён")
    record.status = LicenseStatus.TERMINATED.value
    await _sync(uow, record)
    await uow.record(actor, "license.terminated", record.id, {"reason": reason})
    return record


async def licenses_for_object(uow: UnitOfWork, actor: Actor, object_id: UUID) -> list[License]:
    links = await uow.all(
        select(LicenseObject).where((LicenseObject.trademark_id == object_id) | (LicenseObject.patent_id == object_id))
    )
    result = []
    for link in links:
        record = await uow.session.get(License, link.license_id)
        if record is None or record.org_id != actor.org_id:
            raise NotFound("Договор не найден")
        result.append(record)
    return result
