from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import select

from ip_hub.application.context import Actor, UnitOfWork
from ip_hub.domain import patents as patent_rules
from ip_hub.domain import trademarks as tm_rules
from ip_hub.domain.enums import (
    DeadlineKind,
    DeadlineStatus,
    OfficeActionKind,
    PatentKind,
    PatentStatus,
    TrademarkStatus,
)
from ip_hub.domain.errors import ValidationFailed
from ip_hub.domain.terms import Term, fixed_date_term
from ip_hub.infrastructure.db.models import Deadline, OfficeAction, Patent, Trademark

CLOSED = frozenset({DeadlineStatus.DONE.value, DeadlineStatus.WAIVED.value})
TRADEMARK_KINDS = frozenset(
    {
        DeadlineKind.TM_RENEWAL,
        DeadlineKind.TM_RENEWAL_GRACE,
        DeadlineKind.TM_NON_USE_EXPOSURE,
        DeadlineKind.TM_OFFICE_ACTION,
        DeadlineKind.TM_OBJECTION,
    }
)
PATENT_KINDS = frozenset(
    {DeadlineKind.PATENT_MAINTENANCE, DeadlineKind.PATENT_MAINTENANCE_GRACE, DeadlineKind.PATENT_RESTORATION}
)


@dataclass(frozen=True, slots=True)
class Planned:
    kind: DeadlineKind
    title: str
    term: Term


def initial_status(due_on: date, today: date) -> str:
    return DeadlineStatus.OVERDUE.value if today > due_on else DeadlineStatus.OPEN.value


async def replace(
    uow: UnitOfWork,
    org_id: UUID,
    subject_type: str,
    subject_id: UUID,
    planned: list[Planned],
    managed: frozenset[DeadlineKind],
) -> None:
    existing = await uow.all(select(Deadline).where(Deadline.org_id == org_id, Deadline.subject_id == subject_id))
    kept = set()
    for deadline in existing:
        if deadline.kind not in managed:
            continue
        if deadline.status in CLOSED:
            kept.add(deadline.key)
        else:
            await uow.session.delete(deadline)
    await uow.session.flush()
    today = uow.today()
    for item in planned:
        key = f"{item.kind.value}:{subject_id}:{item.term.ends_on.isoformat()}"
        if key in kept:
            continue
        uow.session.add(
            Deadline(
                org_id=org_id,
                key=key,
                kind=item.kind.value,
                subject_type=subject_type,
                subject_id=subject_id,
                title=item.title,
                nominal_due=item.term.nominal_end,
                due_on=item.term.ends_on,
                basis=list(item.term.basis),
                status=initial_status(item.term.ends_on, today),
            )
        )
    await uow.session.flush()


def trademark_plan(trademark: Trademark, actions: list[OfficeAction], today: date) -> list[Planned]:
    planned: list[Planned] = []
    if trademark.status == TrademarkStatus.REGISTERED and trademark.expiry_date is not None:
        window = tm_rules.renewal_window(trademark.expiry_date)
        planned.append(Planned(DeadlineKind.TM_RENEWAL, f"Продление «{trademark.designation}»", window.regular))
        planned.append(
            Planned(DeadlineKind.TM_RENEWAL_GRACE, f"Продление «{trademark.designation}» в льготный срок", window.grace)
        )
        if trademark.registration_date is not None:
            exposure = tm_rules.non_use_exposure(trademark.registration_date, trademark.last_use_date, today)
            planned.append(
                Planned(
                    DeadlineKind.TM_NON_USE_EXPOSURE,
                    f"«{trademark.designation}»: возникает риск прекращения за неиспользование",
                    fixed_date_term(exposure.vulnerable_from, *exposure.basis),
                )
            )
    for action in actions:
        if action.responded_on is not None:
            continue
        term = tm_rules.office_action_term(
            OfficeActionKind(action.kind),
            action.sent_on,
            copies_requested_on=action.copies_requested_on,
            copies_sent_on=action.copies_sent_on,
            extension_months=action.extension_months,
        ).response
        kind = (
            DeadlineKind.TM_OBJECTION
            if action.kind == OfficeActionKind.REFUSAL_DECISION
            else DeadlineKind.TM_OFFICE_ACTION
        )
        planned.append(Planned(kind, f"«{trademark.designation}»: ответ на {action.kind}", term))
    return planned


async def sync_trademark(uow: UnitOfWork, trademark: Trademark) -> None:
    actions = await uow.all(select(OfficeAction).where(OfficeAction.trademark_id == trademark.id))
    plan = trademark_plan(trademark, actions, uow.today())
    await replace(uow, trademark.org_id, "trademark", trademark.id, plan, TRADEMARK_KINDS)


def patent_expiry(patent: Patent) -> date:
    return patent_rules.term_end(
        PatentKind(patent.kind),
        patent.filing_date,
        design_renewals=patent.design_renewals,
        extension_months=patent.extension_months,
    )


def open_license_year(patent: Patent) -> int | None:
    if patent.open_license_published_on is None:
        return None
    return patent_rules.open_license_start_year(patent.filing_date, patent.open_license_published_on)


def patent_state(patent: Patent, today: date) -> patent_rules.PatentState:
    return patent_rules.patent_state(
        PatentKind(patent.kind),
        patent.filing_date,
        today,
        expires_on=patent_expiry(patent),
        paid_through_year=patent.paid_through_year,
        open_license_from_year=open_license_year(patent),
    )


def patent_plan(patent: Patent, today: date) -> list[Planned]:
    if patent.grant_date is None:
        return []
    state = patent_state(patent, today)
    period = state.next_period
    label = patent.patent_number or patent.title
    if state.status in (PatentStatus.IN_FORCE, PatentStatus.GRACE) and period is not None:
        years = f"{period.first_year}–{period.last_year}"
        return [
            Planned(DeadlineKind.PATENT_MAINTENANCE, f"Пошлина за {years} годы, патент {label}", period.due),
            Planned(
                DeadlineKind.PATENT_MAINTENANCE_GRACE, f"Пошлина за {years} годы (+50%), патент {label}", period.grace
            ),
        ]
    if state.status is PatentStatus.LAPSED_RESTORABLE and state.restoration_until is not None:
        return [Planned(DeadlineKind.PATENT_RESTORATION, f"Восстановление патента {label}", state.restoration_until)]
    return []


async def sync_patent(uow: UnitOfWork, patent: Patent) -> None:
    await replace(uow, patent.org_id, "patent", patent.id, patent_plan(patent, uow.today()), PATENT_KINDS)


async def list_deadlines(
    uow: UnitOfWork, actor: Actor, status: DeadlineStatus | None, until: date | None, subject_id: UUID | None
) -> list[Deadline]:
    query = select(Deadline).where(Deadline.org_id == actor.org_id)
    if status is not None:
        query = query.where(Deadline.status == status.value)
    if until is not None:
        query = query.where(Deadline.due_on <= until)
    if subject_id is not None:
        query = query.where(Deadline.subject_id == subject_id)
    return await uow.all(query.order_by(Deadline.due_on, Deadline.kind))


async def close_deadline(
    uow: UnitOfWork, actor: Actor, deadline_id: UUID, *, waive: bool, note: str | None
) -> Deadline:
    deadline = await uow.owned(actor, Deadline, deadline_id, "Срок")
    if deadline.status in CLOSED:
        raise ValidationFailed("Срок уже закрыт")
    deadline.status = DeadlineStatus.WAIVED.value if waive else DeadlineStatus.DONE.value
    deadline.completed_on = uow.today()
    await uow.record(actor, "deadline.closed", deadline.id, {"status": deadline.status, "note": note})
    return deadline
