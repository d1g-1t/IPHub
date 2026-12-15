from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import select

from ip_hub.application import docket
from ip_hub.application.context import Actor, UnitOfWork
from ip_hub.domain import fees
from ip_hub.domain import patents as patent_rules
from ip_hub.domain import trademarks as tm_rules
from ip_hub.domain.enums import (
    DeadlineKind,
    MarkForm,
    OfficeActionKind,
    PartyKind,
    PatentKind,
    PatentStatus,
    RenewalPhase,
    TrademarkStatus,
)
from ip_hub.domain.errors import DeadlineMissed, TransitionNotAllowed, ValidationFailed
from ip_hub.domain.identifiers import ensure_inn, ensure_ogrn
from ip_hub.infrastructure.db.models import (
    Deadline,
    OfficeAction,
    Party,
    Patent,
    PatentPayment,
    Trademark,
    UseEvidence,
)

STATUS_TRANSITIONS = {
    TrademarkStatus.FILED: frozenset({TrademarkStatus.REFUSED, TrademarkStatus.WITHDRAWN}),
    TrademarkStatus.REGISTERED: frozenset({TrademarkStatus.TERMINATED}),
    TrademarkStatus.REFUSED: frozenset({TrademarkStatus.FILED}),
}


async def create_party(
    uow: UnitOfWork, actor: Actor, name: str, kind: PartyKind, commercial: bool, inn: str | None, ogrn: str | None
) -> Party:
    party = Party(
        org_id=actor.org_id,
        name=name,
        kind=kind.value,
        commercial=commercial,
        inn=ensure_inn(inn),
        ogrn=ensure_ogrn(ogrn),
    )
    uow.session.add(party)
    await uow.session.flush()
    await uow.record(actor, "party.created", party.id, {"kind": kind.value})
    return party


async def list_parties(uow: UnitOfWork, actor: Actor) -> list[Party]:
    return await uow.all(select(Party).where(Party.org_id == actor.org_id).order_by(Party.name))


def classes_of(raw: list[dict[str, int]]) -> list[fees.NiceClass]:
    return [fees.NiceClass(item["number"], item["items"]) for item in raw]


async def create_trademark(
    uow: UnitOfWork,
    actor: Actor,
    *,
    owner_id: UUID,
    designation: str,
    form: MarkForm,
    classes: list[fees.NiceClass],
    filing_date: date,
    application_number: str | None,
    collective: bool,
) -> Trademark:
    await uow.owned(actor, Party, owner_id, "Правообладатель")
    fees.validate_classes(classes)
    if filing_date > uow.today():
        raise ValidationFailed("Дата подачи заявки не может быть в будущем")
    trademark = Trademark(
        org_id=actor.org_id,
        owner_id=owner_id,
        designation=designation,
        form=form.value,
        status=TrademarkStatus.FILED.value,
        collective=collective,
        classes=[{"number": c.number, "items": c.items} for c in classes],
        application_number=application_number,
        filing_date=filing_date,
    )
    uow.session.add(trademark)
    await uow.session.flush()
    await uow.record(actor, "trademark.filed", trademark.id, {"classes": [c.number for c in classes]})
    return trademark


async def list_trademarks(uow: UnitOfWork, actor: Actor, status: TrademarkStatus | None) -> list[Trademark]:
    query = select(Trademark).where(Trademark.org_id == actor.org_id)
    if status is not None:
        query = query.where(Trademark.status == status.value)
    return await uow.all(query.order_by(Trademark.filing_date))


async def register_trademark(
    uow: UnitOfWork,
    actor: Actor,
    trademark_id: UUID,
    *,
    registration_number: str,
    registration_date: date,
    publication_date: date | None,
) -> Trademark:
    trademark = await uow.owned(actor, Trademark, trademark_id, "Товарный знак")
    if trademark.status != TrademarkStatus.FILED:
        raise TransitionNotAllowed("Зарегистрировать можно только знак в статусе FILED")
    if registration_date < trademark.filing_date:
        raise ValidationFailed("Дата регистрации раньше даты подачи заявки")
    if publication_date is not None and publication_date < registration_date:
        raise ValidationFailed("Дата публикации раньше даты регистрации")
    trademark.status = TrademarkStatus.REGISTERED.value
    trademark.registration_number = registration_number
    trademark.registration_date = registration_date
    trademark.publication_date = publication_date
    trademark.expiry_date = tm_rules.protection_end(trademark.filing_date)
    await docket.sync_trademark(uow, trademark)
    await uow.record(actor, "trademark.registered", trademark.id, {"expiry": trademark.expiry_date.isoformat()})
    return trademark


async def change_trademark_status(
    uow: UnitOfWork, actor: Actor, trademark_id: UUID, target: TrademarkStatus, reason: str
) -> Trademark:
    trademark = await uow.owned(actor, Trademark, trademark_id, "Товарный знак")
    current = TrademarkStatus(trademark.status)
    if target not in STATUS_TRANSITIONS.get(current, frozenset()):
        raise TransitionNotAllowed(f"Переход {current} → {target} не допускается")
    trademark.status = target.value
    await docket.sync_trademark(uow, trademark)
    await uow.record(
        actor, "trademark.status", trademark.id, {"from": current.value, "to": target.value, "reason": reason}
    )
    return trademark


@dataclass(frozen=True, slots=True)
class RenewalResult:
    trademark: Trademark
    phase: RenewalPhase
    fee: fees.FeeQuote


async def renew_trademark(
    uow: UnitOfWork, actor: Actor, trademark_id: UUID, filed_on: date, paper: bool
) -> RenewalResult:
    trademark = await uow.owned(actor, Trademark, trademark_id, "Товарный знак")
    if trademark.status != TrademarkStatus.REGISTERED or trademark.expiry_date is None:
        raise TransitionNotAllowed("Продлить можно только зарегистрированный знак")
    if filed_on > uow.today():
        raise ValidationFailed("Дата подачи заявления не может быть в будущем")
    phase, new_expiry = tm_rules.check_renewal_filing(trademark.expiry_date, filed_on)
    quote = fees.trademark_renewal(
        classes_of(trademark.classes), collective=trademark.collective, paper=paper, grace=phase is RenewalPhase.GRACE
    )
    trademark.expiry_date = new_expiry
    trademark.renewals += 1
    await docket.sync_trademark(uow, trademark)
    await uow.record(
        actor,
        "trademark.renewed",
        trademark.id,
        {"phase": phase.value, "expiry": new_expiry.isoformat(), "fee": quote.total},
    )
    return RenewalResult(trademark, phase, quote)


async def add_office_action(
    uow: UnitOfWork,
    actor: Actor,
    trademark_id: UUID,
    *,
    kind: OfficeActionKind,
    sent_on: date,
    copies_requested_on: date | None,
    copies_sent_on: date | None,
    extension_months: int,
) -> OfficeAction:
    trademark = await uow.owned(actor, Trademark, trademark_id, "Товарный знак")
    if trademark.status not in (TrademarkStatus.FILED, TrademarkStatus.REFUSED):
        raise TransitionNotAllowed("Документы экспертизы относятся к заявке до регистрации")
    term = tm_rules.office_action_term(
        kind,
        sent_on,
        copies_requested_on=copies_requested_on,
        copies_sent_on=copies_sent_on,
        extension_months=extension_months,
    )
    action = OfficeAction(
        trademark_id=trademark.id,
        kind=kind.value,
        sent_on=sent_on,
        copies_requested_on=copies_requested_on,
        copies_sent_on=copies_sent_on,
        extension_months=extension_months,
        response_due=term.response.ends_on,
    )
    uow.session.add(action)
    await uow.session.flush()
    await docket.sync_trademark(uow, trademark)
    await uow.record(
        actor, "trademark.office_action", trademark.id, {"kind": kind.value, "due": action.response_due.isoformat()}
    )
    return action


async def respond_office_action(
    uow: UnitOfWork, actor: Actor, trademark_id: UUID, action_id: UUID, responded_on: date
) -> OfficeAction:
    trademark = await uow.owned(actor, Trademark, trademark_id, "Товарный знак")
    action = await uow.session.get(OfficeAction, action_id)
    if action is None or action.trademark_id != trademark.id:
        raise ValidationFailed("Документ экспертизы не относится к этому знаку")
    if action.responded_on is not None:
        raise TransitionNotAllowed("Ответ уже зафиксирован")
    if responded_on > action.response_due:
        raise DeadlineMissed(f"Срок ответа истёк {action.response_due:%d.%m.%Y}")
    action.responded_on = responded_on
    await docket.sync_trademark(uow, trademark)
    await uow.record(actor, "trademark.office_action_answered", trademark.id, {"action": str(action.id)})
    return action


async def list_office_actions(uow: UnitOfWork, actor: Actor, trademark_id: UUID) -> list[OfficeAction]:
    await uow.owned(actor, Trademark, trademark_id, "Товарный знак")
    return await uow.all(
        select(OfficeAction).where(OfficeAction.trademark_id == trademark_id).order_by(OfficeAction.sent_on)
    )


async def add_use_evidence(
    uow: UnitOfWork, actor: Actor, trademark_id: UUID, used_on: date, nice_class: int, description: str
) -> UseEvidence:
    trademark = await uow.owned(actor, Trademark, trademark_id, "Товарный знак")
    if used_on > uow.today():
        raise ValidationFailed("Дата использования не может быть в будущем")
    if nice_class not in {c["number"] for c in trademark.classes}:
        raise ValidationFailed(
            "Использование для класса, не входящего в регистрацию, не подтверждает использование знака"
        )
    item = UseEvidence(trademark_id=trademark.id, used_on=used_on, nice_class=nice_class, description=description)
    uow.session.add(item)
    if trademark.last_use_date is None or used_on > trademark.last_use_date:
        trademark.last_use_date = used_on
    await uow.session.flush()
    await docket.sync_trademark(uow, trademark)
    await uow.record(
        actor, "trademark.use_recorded", trademark.id, {"used_on": used_on.isoformat(), "class": nice_class}
    )
    return item


@dataclass(frozen=True, slots=True)
class NonUseRisk:
    exposure: tm_rules.NonUseExposure
    unused_classes: list[int]


async def non_use_risk(uow: UnitOfWork, actor: Actor, trademark_id: UUID) -> NonUseRisk:
    trademark = await uow.owned(actor, Trademark, trademark_id, "Товарный знак")
    if trademark.registration_date is None:
        raise ValidationFailed("Знак не зарегистрирован")
    today = uow.today()
    exposure = tm_rules.non_use_exposure(trademark.registration_date, trademark.last_use_date, today)
    evidence = await uow.all(select(UseEvidence).where(UseEvidence.trademark_id == trademark.id))
    cutoff = tm_rules.add_years(today, -3)
    used = {e.nice_class for e in evidence if e.used_on > cutoff}
    unused = sorted(c["number"] for c in trademark.classes if c["number"] not in used)
    return NonUseRisk(exposure, unused)


async def receive_non_use_proposal(
    uow: UnitOfWork, actor: Actor, trademark_id: UUID, sent_on: date, sender: str
) -> tuple[tm_rules.NonUseProposalTimeline, Deadline]:
    trademark = await uow.owned(actor, Trademark, trademark_id, "Товарный знак")
    if trademark.registration_date is None:
        raise ValidationFailed("Знак не зарегистрирован")
    timeline = tm_rules.non_use_proposal_timeline(sent_on, trademark.registration_date)
    deadline = Deadline(
        org_id=actor.org_id,
        key=f"{DeadlineKind.TM_NON_USE_PROPOSAL_REPLY.value}:{trademark.id}:{sent_on.isoformat()}",
        kind=DeadlineKind.TM_NON_USE_PROPOSAL_REPLY.value,
        subject_type="trademark",
        subject_id=trademark.id,
        title=f"«{trademark.designation}»: предложение о неиспользовании от {sender}",
        nominal_due=timeline.reply_until.nominal_end,
        due_on=timeline.reply_until.ends_on,
        basis=list(timeline.reply_until.basis),
        status=docket.initial_status(timeline.reply_until.ends_on, uow.today()),
    )
    uow.session.add(deadline)
    await uow.session.flush()
    await uow.record(actor, "trademark.non_use_proposal", trademark.id, {"sent_on": sent_on.isoformat()})
    return timeline, deadline


async def trademark_timeline(uow: UnitOfWork, actor: Actor, trademark_id: UUID) -> list[dict[str, Any]]:
    trademark = await uow.owned(actor, Trademark, trademark_id, "Товарный знак")
    events: list[dict[str, Any]] = [
        {"on": trademark.filing_date, "event": "Подача заявки", "basis": [tm_rules.ART_1491_1]}
    ]
    if trademark.registration_date:
        events.append(
            {"on": trademark.registration_date, "event": f"Регистрация № {trademark.registration_number}", "basis": []}
        )
    if trademark.publication_date:
        window = tm_rules.invalidation_window(trademark.publication_date, relative_grounds=True)
        events.append({"on": trademark.publication_date, "event": "Публикация сведений о регистрации", "basis": []})
        if window is not None:
            events.append(
                {
                    "on": window.ends_on,
                    "event": "Окончание срока оспаривания по пп. 6, 7, 10 ст. 1483",
                    "basis": list(window.basis),
                }
            )
    for action in await list_office_actions(uow, actor, trademark_id):
        events.append({"on": action.sent_on, "event": f"Документ экспертизы: {action.kind}", "basis": []})
        events.append({"on": action.response_due, "event": f"Срок ответа: {action.kind}", "basis": []})
    for deadline in await uow.all(select(Deadline).where(Deadline.subject_id == trademark.id)):
        events.append(
            {"on": deadline.due_on, "event": f"{deadline.title} [{deadline.status}]", "basis": deadline.basis}
        )
    if trademark.expiry_date:
        events.append(
            {
                "on": trademark.expiry_date,
                "event": "Окончание срока действия исключительного права",
                "basis": [tm_rules.ART_1491_1],
            }
        )
    return sorted(events, key=lambda e: e["on"])


async def create_patent(
    uow: UnitOfWork,
    actor: Actor,
    *,
    owner_id: UUID,
    title: str,
    kind: PatentKind,
    filing_date: date,
    application_number: str | None,
    patent_number: str | None,
    grant_date: date | None,
    paid_through_year: int,
    design_renewals: int,
    extension_months: int,
    open_license_published_on: date | None,
) -> Patent:
    await uow.owned(actor, Party, owner_id, "Правообладатель")
    patent_rules.term_end(kind, filing_date, design_renewals=design_renewals, extension_months=extension_months)
    if filing_date > uow.today():
        raise ValidationFailed("Дата подачи заявки не может быть в будущем")
    if grant_date is not None and grant_date < filing_date:
        raise ValidationFailed("Дата выдачи патента раньше даты подачи")
    if (grant_date is None) != (patent_number is None):
        raise ValidationFailed("Номер и дата патента указываются вместе")
    if paid_through_year < 5 or (paid_through_year - 5) % 5:
        raise ValidationFailed("Оплачено может быть по 5, 10, 15, 20 или 25 год включительно")
    patent = Patent(
        org_id=actor.org_id,
        owner_id=owner_id,
        title=title,
        kind=kind.value,
        filing_date=filing_date,
        application_number=application_number,
        patent_number=patent_number,
        grant_date=grant_date,
        paid_through_year=paid_through_year,
        design_renewals=design_renewals,
        extension_months=extension_months,
        open_license_published_on=open_license_published_on,
    )
    uow.session.add(patent)
    await uow.session.flush()
    await docket.sync_patent(uow, patent)
    await uow.record(actor, "patent.created", patent.id, {"kind": kind.value})
    return patent


async def list_patents(uow: UnitOfWork, actor: Actor) -> list[Patent]:
    return await uow.all(select(Patent).where(Patent.org_id == actor.org_id).order_by(Patent.filing_date))


def schedule_of(patent: Patent) -> tuple[patent_rules.MaintenancePeriod, ...]:
    return patent_rules.maintenance_schedule(
        PatentKind(patent.kind),
        patent.filing_date,
        expires_on=docket.patent_expiry(patent),
        paid_through_year=patent.paid_through_year,
        open_license_from_year=docket.open_license_year(patent),
    )


@dataclass(frozen=True, slots=True)
class PaymentResult:
    payment: PatentPayment
    quote: fees.FeeQuote
    state: patent_rules.PatentState


async def record_payment(
    uow: UnitOfWork, actor: Actor, patent_id: UUID, first_year: int, paid_on: date, restoration: bool
) -> PaymentResult:
    patent = await uow.owned(actor, Patent, patent_id, "Патент")
    if patent.grant_date is None:
        raise ValidationFailed("Патент ещё не выдан")
    if paid_on > uow.today():
        raise ValidationFailed("Дата оплаты не может быть в будущем")
    period = next((p for p in schedule_of(patent) if p.first_year == first_year), None)
    if period is None:
        raise ValidationFailed("Такого периода поддержания у патента нет")
    if period.paid:
        raise ValidationFailed("Период уже оплачен")
    if first_year != patent.paid_through_year + 1:
        raise ValidationFailed(f"Сначала оплачивается период с {patent.paid_through_year + 1}-го года")
    if paid_on < period.opens_on:
        raise ValidationFailed(
            f"Пошлину можно уплатить не ранее {period.opens_on:%d.%m.%Y}", basis=patent_rules.MAINTENANCE_DUE
        )
    state = docket.patent_state(patent, paid_on)
    grace = False
    if restoration:
        if state.status is not PatentStatus.LAPSED_RESTORABLE:
            raise ValidationFailed(
                "Восстановление возможно только для прекращённого за неуплату патента", basis=patent_rules.ART_1400
            )
        quote = patent_rules.restoration_quote(
            PatentKind(patent.kind),
            patent.filing_date,
            paid_on,
            expires_on=docket.patent_expiry(patent),
            paid_through_year=patent.paid_through_year,
        )
    elif paid_on <= period.due.ends_on:
        quote = period.quote
    elif paid_on <= period.grace.ends_on:
        quote, grace = period.grace_quote, True
    else:
        raise DeadlineMissed(
            "Срок уплаты истёк — действие патента прекращено, нужна процедура восстановления",
            basis=patent_rules.ART_1399,
        )
    payment = PatentPayment(
        patent_id=patent.id,
        first_year=period.first_year,
        last_year=period.last_year,
        amount=quote.total,
        paid_on=paid_on,
        grace=grace,
        restoration=restoration,
    )
    uow.session.add(payment)
    patent.paid_through_year = period.last_year
    await uow.session.flush()
    await docket.sync_patent(uow, patent)
    await uow.record(
        actor, "patent.fee_paid", patent.id, {"years": [period.first_year, period.last_year], "amount": quote.total}
    )
    return PaymentResult(payment, quote, docket.patent_state(patent, uow.today()))


async def list_payments(uow: UnitOfWork, actor: Actor, patent_id: UUID) -> list[PatentPayment]:
    await uow.owned(actor, Patent, patent_id, "Патент")
    return await uow.all(
        select(PatentPayment).where(PatentPayment.patent_id == patent_id).order_by(PatentPayment.first_year)
    )
