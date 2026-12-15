from collections import Counter
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select

from ip_hub.application import docket
from ip_hub.application.context import Actor, UnitOfWork
from ip_hub.application.portfolio import classes_of
from ip_hub.domain import fees
from ip_hub.domain import trademarks as tm_rules
from ip_hub.domain.enums import AlertStatus, DeadlineStatus, PatentStatus, TrademarkStatus
from ip_hub.domain.terms import add_months
from ip_hub.infrastructure.db.models import Alert, Deadline, EnforcementCase, License, Patent, Trademark


async def portfolio_summary(uow: UnitOfWork, actor: Actor) -> dict[str, Any]:
    today = uow.today()
    org = actor.org_id
    trademarks = await uow.all(select(Trademark).where(Trademark.org_id == org))
    patents = await uow.all(select(Patent).where(Patent.org_id == org))
    deadlines = await uow.all(select(Deadline).where(Deadline.org_id == org))
    alerts = await uow.all(select(Alert).where(Alert.org_id == org, Alert.status == AlertStatus.NEW.value))
    cases = await uow.all(select(EnforcementCase).where(EnforcementCase.org_id == org))
    licenses = await uow.all(select(License).where(License.org_id == org))
    exposed = 0
    for mark in trademarks:
        if mark.status == TrademarkStatus.REGISTERED and mark.registration_date is not None:
            exposed += tm_rules.non_use_exposure(mark.registration_date, mark.last_use_date, today).vulnerable_now
    open_deadlines = [d for d in deadlines if d.status in (DeadlineStatus.OPEN.value, DeadlineStatus.OVERDUE.value)]
    return {
        "as_of": today,
        "trademarks": dict(Counter(m.status for m in trademarks)),
        "patents": dict(Counter(docket.patent_state(p, today).status.value for p in patents if p.grant_date)),
        "patent_applications": sum(1 for p in patents if p.grant_date is None),
        "non_use_exposed": exposed,
        "deadlines_open": sum(1 for d in open_deadlines if d.status == DeadlineStatus.OPEN.value),
        "deadlines_overdue": sum(1 for d in open_deadlines if d.status == DeadlineStatus.OVERDUE.value),
        "next_deadline": min((d.due_on for d in open_deadlines if d.due_on >= today), default=None),
        "alerts_new": len(alerts),
        "cases": dict(Counter(c.stage for c in cases)),
        "licenses": dict(Counter(lic.status for lic in licenses)),
    }


@dataclass(frozen=True, slots=True)
class ForecastItem:
    due_on: date
    subject: str
    action: str
    amount: int
    codes: list[str]


async def fee_forecast(uow: UnitOfWork, actor: Actor, months: int) -> list[ForecastItem]:
    today = uow.today()
    horizon = add_months(today, months)
    items: list[ForecastItem] = []
    marks = await uow.all(
        select(Trademark).where(Trademark.org_id == actor.org_id, Trademark.status == TrademarkStatus.REGISTERED.value)
    )
    for mark in marks:
        if mark.expiry_date is None:
            continue
        window = tm_rules.renewal_window(mark.expiry_date)
        if window.phase(today) is tm_rules.RenewalPhase.LAPSED or window.regular.ends_on > horizon:
            continue
        grace = window.phase(today) is tm_rules.RenewalPhase.GRACE
        quote = fees.trademark_renewal(classes_of(mark.classes), collective=mark.collective, grace=grace)
        due = window.grace.ends_on if grace else window.regular.ends_on
        items.append(
            ForecastItem(due, f"ТЗ «{mark.designation}»", "Продление", quote.total, [line.code for line in quote.lines])
        )
    for patent in await uow.all(select(Patent).where(Patent.org_id == actor.org_id, Patent.grant_date.is_not(None))):
        state = docket.patent_state(patent, today)
        period = state.next_period
        if period is None or state.status not in (PatentStatus.IN_FORCE, PatentStatus.GRACE):
            continue
        grace = state.status is PatentStatus.GRACE
        due = period.grace.ends_on if grace else period.due.ends_on
        if due > horizon:
            continue
        quote = period.grace_quote if grace else period.quote
        items.append(
            ForecastItem(
                due,
                f"Патент {patent.patent_number}",
                f"Поддержание {period.first_year}–{period.last_year} гг.",
                quote.total,
                [line.code for line in quote.lines],
            )
        )
    return sorted(items, key=lambda i: i.due_on)
