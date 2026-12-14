from dataclasses import dataclass
from datetime import date, timedelta

from ip_hub.domain.enums import PatentKind, PatentStatus
from ip_hub.domain.errors import DeadlineMissed, ValidationFailed
from ip_hub.domain.fees import FeeQuote, maintenance_period, patent_restoration
from ip_hub.domain.terms import Term, add_months, add_years, fixed_date_term, term_in_months, term_in_years

BASE_TERM_YEARS = {PatentKind.INVENTION: 20, PatentKind.UTILITY_MODEL: 10, PatentKind.INDUSTRIAL_DESIGN: 5}
DESIGN_RENEWAL_YEARS = 5
DESIGN_MAX_YEARS = 25
MAX_DESIGN_RENEWALS = (DESIGN_MAX_YEARS - 5) // DESIGN_RENEWAL_YEARS
MAX_PHARMA_EXTENSION_MONTHS = 60
ART_1363_1 = (
    "п. 1 ст. 1363 ГК РФ: срок действия с даты подачи заявки — 20 лет для изобретений, "
    "10 лет для полезных моделей, 5 лет для промышленных образцов"
)
ART_1363_2 = (
    "п. 2 ст. 1363 ГК РФ: срок патента на изобретение для лекарственного средства, пестицида или агрохимиката "
    "продлевается не более чем на пять лет"
)
ART_1363_3 = (
    "п. 3 ст. 1363 ГК РФ: срок патента на промышленный образец продлевается на пять лет, "
    "но в целом не более чем на двадцать пять лет с даты подачи заявки"
)
ART_1399 = (
    "абз. 3 ст. 1399 ГК РФ: при неуплате пошлины за поддержание патента действие прекращается "
    "по истечении установленного срока для уплаты"
)
ART_1400 = (
    "п. 1 ст. 1400 ГК РФ: ходатайство о восстановлении подаётся в течение трёх лет со дня истечения срока уплаты, "
    "но до истечения срока действия патента"
)
ART_1400_3 = (
    "п. 3 ст. 1400 ГК РФ: у лица, начавшего использование в период прекращения, возникает право послепользования"
)
FIRST_PERIOD_YEARS = (6, 11, 16, 21)


def term_end(kind: PatentKind, filing: date, *, design_renewals: int = 0, extension_months: int = 0) -> date:
    if design_renewals < 0 or extension_months < 0:
        raise ValidationFailed("Продление не может быть отрицательным")
    years = BASE_TERM_YEARS[kind]
    if design_renewals:
        if kind is not PatentKind.INDUSTRIAL_DESIGN:
            raise ValidationFailed(
                "Продление на пять лет предусмотрено только для промышленных образцов", basis=ART_1363_3
            )
        years += DESIGN_RENEWAL_YEARS * design_renewals
        if years > DESIGN_MAX_YEARS:
            raise ValidationFailed("Срок промышленного образца не может превышать 25 лет", basis=ART_1363_3)
    if extension_months:
        if kind is not PatentKind.INVENTION:
            raise ValidationFailed("Продление по п. 2 ст. 1363 возможно только для изобретений", basis=ART_1363_2)
        if extension_months > MAX_PHARMA_EXTENSION_MONTHS:
            raise ValidationFailed("Продление не может превышать пять лет", basis=ART_1363_2)
    return add_months(add_years(filing, years), extension_months)


def patent_year(filing: date, day: date) -> int:
    if day < filing:
        raise ValidationFailed("Дата раньше даты подачи заявки")
    year = 1
    while add_years(filing, year) <= day:
        year += 1
    return year


@dataclass(frozen=True, slots=True)
class MaintenancePeriod:
    first_year: int
    last_year: int
    opens_on: date
    due: Term
    grace: Term
    quote: FeeQuote
    grace_quote: FeeQuote
    paid: bool


def maintenance_schedule(
    kind: PatentKind,
    filing: date,
    *,
    expires_on: date,
    paid_through_year: int = 5,
    open_license_from_year: int | None = None,
) -> tuple[MaintenancePeriod, ...]:
    periods = []
    for first in FIRST_PERIOD_YEARS:
        starts = add_years(filing, first - 1)
        if starts >= expires_on:
            break
        due = fixed_date_term(starts, MAINTENANCE_DUE, ART_1399)
        last = min(first + 4, patent_year(filing, expires_on - timedelta(days=1)))
        periods.append(
            MaintenancePeriod(
                first_year=first,
                last_year=last,
                opens_on=add_years(filing, first - 2) + timedelta(days=1),
                due=due,
                grace=term_in_months(starts, 6, MAINTENANCE_GRACE, ART_1399),
                quote=maintenance_period(kind, first, open_license_from_year=open_license_from_year, last_year=last),
                grace_quote=maintenance_period(
                    kind, first, grace=True, open_license_from_year=open_license_from_year, last_year=last
                ),
                paid=paid_through_year >= last,
            )
        )
    return tuple(periods)


MAINTENANCE_DUE = (
    "п. 10 Положения о пошлинах (ПП РФ № 941): пошлина за 5-летний период уплачивается "
    "в течение последнего года предыдущего периода"
)
MAINTENANCE_GRACE = (
    "п. 10 Положения о пошлинах (ПП РФ № 941): дополнительный срок 6 месяцев с увеличением пошлины на 50%"
)


@dataclass(frozen=True, slots=True)
class PatentState:
    status: PatentStatus
    expires_on: date
    next_period: MaintenancePeriod | None
    restoration_until: Term | None
    basis: tuple[str, ...]


def patent_state(
    kind: PatentKind,
    filing: date,
    today: date,
    *,
    expires_on: date,
    paid_through_year: int = 5,
    open_license_from_year: int | None = None,
) -> PatentState:
    if today > expires_on:
        return PatentState(PatentStatus.EXPIRED, expires_on, None, None, (ART_1363_1,))
    schedule = maintenance_schedule(
        kind,
        filing,
        expires_on=expires_on,
        paid_through_year=paid_through_year,
        open_license_from_year=open_license_from_year,
    )
    unpaid = next((p for p in schedule if not p.paid), None)
    if unpaid is None or today <= unpaid.due.ends_on:
        return PatentState(PatentStatus.IN_FORCE, expires_on, unpaid, None, (ART_1363_1, MAINTENANCE_DUE))
    if today <= unpaid.grace.ends_on:
        return PatentState(PatentStatus.GRACE, expires_on, unpaid, None, (MAINTENANCE_GRACE,))
    restoration = restoration_deadline(unpaid.grace.ends_on, expires_on)
    status = PatentStatus.LAPSED_RESTORABLE if today <= restoration.ends_on else PatentStatus.LAPSED
    return PatentState(status, expires_on, unpaid, restoration, (ART_1399, ART_1400, ART_1400_3))


def restoration_deadline(payment_term_end: date, expires_on: date) -> Term:
    three_years = term_in_years(payment_term_end, 3, ART_1400)
    if three_years.nominal_end <= expires_on:
        return three_years
    return fixed_date_term(expires_on, ART_1400)


def restoration_quote(
    kind: PatentKind, filing: date, petition_on: date, *, expires_on: date, paid_through_year: int
) -> FeeQuote:
    state = patent_state(kind, filing, petition_on, expires_on=expires_on, paid_through_year=paid_through_year)
    if state.status is not PatentStatus.LAPSED_RESTORABLE or state.next_period is None:
        if state.status is PatentStatus.LAPSED:
            raise DeadlineMissed("Срок подачи ходатайства о восстановлении истёк", basis=ART_1400)
        raise ValidationFailed("Патент не прекращён за неуплату — восстановление не требуется", basis=ART_1400)
    return patent_restoration(kind, patent_year(filing, petition_on), state.next_period.first_year)


def open_license_start_year(filing: date, published_on: date) -> int:
    return patent_year(filing, published_on) + 1
