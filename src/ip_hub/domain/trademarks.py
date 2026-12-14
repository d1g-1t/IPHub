from dataclasses import dataclass
from datetime import date, timedelta

from ip_hub.domain.enums import OfficeActionKind, RenewalPhase
from ip_hub.domain.errors import DeadlineMissed, ValidationFailed
from ip_hub.domain.terms import (
    Term,
    add_months,
    add_years,
    fixed_date_term,
    term_in_days,
    term_in_months,
    term_in_years,
)

TERM_YEARS = 10
ART_1491_1 = (
    "п. 1 ст. 1491 ГК РФ: исключительное право на товарный знак действует в течение десяти лет "
    "с даты подачи заявки (по выделенной заявке — с даты подачи первоначальной заявки)"
)
ART_1491_2 = (
    "п. 2 ст. 1491 ГК РФ: срок продлевается на десять лет по заявлению, поданному в течение последнего года действия права, "
    "неограниченное число раз"
)
ART_1491_GRACE = (
    "абз. 3 п. 2 ст. 1491 ГК РФ: по ходатайству предоставляется шесть месяцев по истечении срока действия права "
    "для подачи заявления о продлении"
)
ART_1486_THREE_YEARS = (
    "п. 1 ст. 1486 ГК РФ: правовая охрана может быть прекращена досрочно вследствие неиспользования "
    "непрерывно в течение трёх лет; предложение заинтересованного лица направляется не ранее чем через три года "
    "с даты государственной регистрации"
)
ART_1486_REPLY = (
    "абз. 4 п. 1 ст. 1486 ГК РФ: если в течение двух месяцев со дня направления предложения правообладатель "
    "не откажется от права и не заключит договор об отчуждении, заинтересованное лицо в тридцатидневный срок "
    "по истечении двух месяцев вправе обратиться в суд"
)
ART_1486_REPEAT = (
    "абз. 5 п. 1 ст. 1486 ГК РФ: новое предложение — не ранее чем через три месяца со дня направления предыдущего"
)
ART_1486_BURDEN = "п. 3 ст. 1486 ГК РФ: бремя доказывания использования товарного знака лежит на правообладателе"
ART_1497_4 = (
    "п. 4 ст. 1497 ГК РФ: дополнительные материалы представляются в течение трёх месяцев со дня направления запроса; "
    "срок может быть продлён не более чем на шесть месяцев"
)
ART_1499_3 = (
    "п. 3 ст. 1499 ГК РФ: доводы заявителя учитываются, если представлены в течение шести месяцев "
    "со дня направления уведомления"
)
ART_1500_1 = (
    "п. 1 ст. 1500 ГК РФ: решение может быть оспорено возражением в течение четырёх месяцев со дня направления решения "
    "или запрошенных копий противопоставленных материалов, если копии запрошены в течение двух месяцев"
)
ART_1512_2_2 = (
    "пп. 2 п. 2 ст. 1512 ГК РФ: по основаниям пп. 6, 7 и 10 ст. 1483 охрана оспаривается в течение пяти лет "
    "со дня публикации сведений о регистрации"
)
ART_1512_2_1 = "пп. 1 п. 2 ст. 1512 ГК РФ: по основаниям пп. 1–5, 8 и 9 ст. 1483 — в течение всего срока действия права"


def protection_end(filing_date: date, renewals: int = 0) -> date:
    if renewals < 0:
        raise ValidationFailed("Число продлений не может быть отрицательным")
    return add_years(filing_date, TERM_YEARS * (1 + renewals))


@dataclass(frozen=True, slots=True)
class RenewalWindow:
    expiry: date
    opens_on: date
    regular: Term
    grace: Term

    def phase(self, today: date) -> RenewalPhase:
        if today < self.opens_on:
            return RenewalPhase.NOT_YET_OPEN
        if today <= self.regular.ends_on:
            return RenewalPhase.OPEN
        if today <= self.grace.ends_on:
            return RenewalPhase.GRACE
        return RenewalPhase.LAPSED

    @property
    def renewed_expiry(self) -> date:
        return add_years(self.expiry, TERM_YEARS)


def renewal_window(expiry: date) -> RenewalWindow:
    return RenewalWindow(
        expiry=expiry,
        opens_on=add_years(expiry, -1) + timedelta(days=1),
        regular=fixed_date_term(expiry, ART_1491_1, ART_1491_2),
        grace=term_in_months(expiry, 6, ART_1491_GRACE),
    )


def check_renewal_filing(expiry: date, filed_on: date) -> tuple[RenewalPhase, date]:
    window = renewal_window(expiry)
    phase = window.phase(filed_on)
    if phase is RenewalPhase.NOT_YET_OPEN:
        raise ValidationFailed(
            f"Заявление о продлении можно подать не ранее {window.opens_on:%d.%m.%Y}", basis=ART_1491_2
        )
    if phase is RenewalPhase.LAPSED:
        raise DeadlineMissed(
            f"Срок для продления, включая дополнительные шесть месяцев, истёк {window.grace.ends_on:%d.%m.%Y}",
            basis=ART_1491_GRACE,
        )
    return phase, window.renewed_expiry


@dataclass(frozen=True, slots=True)
class NonUseExposure:
    proposal_allowed_from: date
    vulnerable_from: date
    vulnerable_now: bool
    days_until_vulnerable: int
    basis: tuple[str, ...]


def non_use_exposure(registration_date: date, last_use: date | None, today: date) -> NonUseExposure:
    if last_use is not None and last_use > today:
        raise ValidationFailed("Дата последнего использования не может быть в будущем")
    proposal_allowed_from = add_years(registration_date, 3) + timedelta(days=1)
    use_gap_end = add_years(last_use, 3) + timedelta(days=1) if last_use is not None else proposal_allowed_from
    vulnerable_from = max(proposal_allowed_from, use_gap_end)
    return NonUseExposure(
        proposal_allowed_from=proposal_allowed_from,
        vulnerable_from=vulnerable_from,
        vulnerable_now=today >= vulnerable_from,
        days_until_vulnerable=max(0, (vulnerable_from - today).days),
        basis=(ART_1486_THREE_YEARS, ART_1486_BURDEN),
    )


@dataclass(frozen=True, slots=True)
class NonUseProposalTimeline:
    reply_until: Term
    lawsuit_until: Term
    next_proposal_from: date


def non_use_proposal_timeline(sent_on: date, registration_date: date) -> NonUseProposalTimeline:
    if sent_on < add_years(registration_date, 3):
        raise ValidationFailed(
            "Предложение направлено ранее чем через три года с даты регистрации", basis=ART_1486_THREE_YEARS
        )
    reply = term_in_months(sent_on, 2, ART_1486_REPLY)
    lawsuit = term_in_days(reply.nominal_end, 30, ART_1486_REPLY)
    return NonUseProposalTimeline(
        reply_until=reply, lawsuit_until=lawsuit, next_proposal_from=add_months(sent_on, 3) + timedelta(days=1)
    )


@dataclass(frozen=True, slots=True)
class OfficeActionTerm:
    kind: OfficeActionKind
    response: Term
    max_extension_months: int


def office_action_term(
    kind: OfficeActionKind,
    sent_on: date,
    *,
    copies_requested_on: date | None = None,
    copies_sent_on: date | None = None,
    extension_months: int = 0,
) -> OfficeActionTerm:
    if extension_months < 0:
        raise ValidationFailed("Продление не может быть отрицательным")
    if kind is OfficeActionKind.PROVISIONAL_REFUSAL_NOTICE:
        if extension_months:
            raise ValidationFailed(
                "Для уведомления по п. 3 ст. 1499 продление срока не предусмотрено", basis=ART_1499_3
            )
        return OfficeActionTerm(kind, term_in_months(sent_on, 6, ART_1499_3), 0)
    trigger = _copies_trigger(sent_on, copies_requested_on, copies_sent_on)
    if kind is OfficeActionKind.REQUEST_FOR_MATERIALS:
        if extension_months > 6:
            raise ValidationFailed("Срок ответа на запрос продлевается не более чем на шесть месяцев", basis=ART_1497_4)
        return OfficeActionTerm(kind, term_in_months(trigger, 3 + extension_months, ART_1497_4), 6)
    if extension_months:
        raise ValidationFailed("Срок подачи возражения не продлевается", basis=ART_1500_1)
    return OfficeActionTerm(kind, term_in_months(trigger, 4, ART_1500_1), 0)


def _copies_trigger(sent_on: date, copies_requested_on: date | None, copies_sent_on: date | None) -> date:
    if copies_requested_on is None:
        return sent_on
    if copies_requested_on < sent_on:
        raise ValidationFailed("Копии не могут быть запрошены раньше направления документа")
    if copies_requested_on > add_months(sent_on, 2):
        return sent_on
    if copies_sent_on is None:
        raise ValidationFailed("Укажите дату направления запрошенных копий: срок исчисляется с неё")
    if copies_sent_on < copies_requested_on:
        raise ValidationFailed("Копии не могут быть направлены раньше запроса")
    return copies_sent_on


def invalidation_window(publication_date: date, *, relative_grounds: bool) -> Term | None:
    if relative_grounds:
        return term_in_years(publication_date, 5, ART_1512_2_2)
    return None
