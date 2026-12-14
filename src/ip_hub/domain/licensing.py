from dataclasses import dataclass, field
from datetime import date

from ip_hub.domain.enums import PartyKind, RoyaltyKind, Severity
from ip_hub.domain.fees import FeeQuote, disposal_registration
from ip_hub.domain.terms import add_years

ART_1235_2 = "п. 2 ст. 1235 ГК РФ: лицензионный договор заключается в письменной форме, иначе он недействителен"
ART_1235_3 = (
    "п. 3 ст. 1235 ГК РФ: если территория не указана, лицензиат вправе использовать объект на всей территории РФ"
)
ART_1235_4 = "п. 4 ст. 1235 ГК РФ: срок договора не может превышать срок действия исключительного права"
ART_1235_4_DEFAULT = "абз. 2 п. 4 ст. 1235 ГК РФ: если срок не определён, договор считается заключённым на пять лет"
ART_1235_5 = (
    "абз. 2 п. 5 ст. 1235 ГК РФ: при отсутствии в возмездном договоре условия о размере вознаграждения "
    "или порядке его определения договор считается незаключённым"
)
ART_1235_5_1 = (
    "п. 5.1 ст. 1235 ГК РФ: не допускается безвозмездная исключительная лицензия между коммерческими организациями "
    "на территории всего мира и на весь срок действия права"
)
ART_1235_6 = (
    "п. 6 ст. 1235 ГК РФ: договор должен содержать предмет с номером патента или свидетельства и способы использования"
)
ART_1489_1_1 = "п. 1.1 ст. 1489 ГК РФ: лицензия на товарный знак должна содержать перечень товаров"
ART_1489_1 = (
    "п. 1 ст. 1489 ГК РФ: лицензия выдаётся в отношении всех или части товаров, для которых знак зарегистрирован"
)
ART_1232_6 = (
    "п. 6 ст. 1232 ГК РФ: без государственной регистрации предоставление права использования считается несостоявшимся"
)
ART_1489_2 = (
    "п. 2 ст. 1489 ГК РФ: лицензиат обеспечивает качество товаров по требованиям лицензиара; ответственность солидарная"
)


@dataclass(frozen=True, slots=True)
class LicensedObject:
    kind: str
    document_number: str | None
    expires_on: date
    registered_classes: frozenset[int] = frozenset()
    renewable: bool = False


@dataclass(frozen=True, slots=True)
class LicenseParty:
    name: str
    kind: PartyKind
    commercial: bool = True


@dataclass(frozen=True, slots=True)
class LicenseTerms:
    licensor: LicenseParty
    licensee: LicenseParty
    objects: tuple[LicensedObject, ...]
    concluded_on: date
    written: bool = True
    exclusive: bool = False
    territory: str | None = None
    worldwide: bool = False
    ends_on: date | None = None
    royalty: RoyaltyKind = RoyaltyKind.FIXED
    royalty_terms_specified: bool = True
    methods_of_use: tuple[str, ...] = ()
    licensed_classes: frozenset[int] = frozenset()
    quality_control: bool = False


@dataclass(frozen=True, slots=True)
class Finding:
    severity: Severity
    code: str
    message: str
    basis: str


@dataclass(frozen=True, slots=True)
class LicenseReview:
    findings: tuple[Finding, ...]
    effective_territory: str
    effective_end: date
    registration_fee: FeeQuote
    basis: tuple[str, ...] = field(default=())

    @property
    def concluded(self) -> bool:
        return not any(f.severity is Severity.BLOCKER for f in self.findings)


def review_license(terms: LicenseTerms) -> LicenseReview:
    findings: list[Finding] = []

    def add(severity: Severity, code: str, message: str, basis: str) -> None:
        findings.append(Finding(severity, code, message, basis))

    if not terms.objects:
        add(Severity.BLOCKER, "NO_SUBJECT", "Не указан предмет договора", ART_1235_6)
    if not terms.written:
        add(Severity.BLOCKER, "NOT_WRITTEN", "Договор не заключён в письменной форме", ART_1235_2)
    for obj in terms.objects:
        if not obj.document_number:
            add(
                Severity.BLOCKER,
                "NO_DOCUMENT_NUMBER",
                f"Для объекта «{obj.kind}» не указан номер патента или свидетельства",
                ART_1235_6,
            )
    if not terms.methods_of_use:
        add(Severity.BLOCKER, "NO_METHODS", "Не указаны способы использования", ART_1235_6)

    trademarks = [o for o in terms.objects if o.kind == "TRADEMARK"]
    if trademarks:
        if not terms.licensed_classes:
            add(Severity.BLOCKER, "NO_GOODS", "Не указан перечень товаров и услуг для товарного знака", ART_1489_1_1)
        else:
            registered = frozenset().union(*(o.registered_classes for o in trademarks))
            extra = sorted(terms.licensed_classes - registered)
            if extra:
                add(
                    Severity.BLOCKER,
                    "GOODS_OUTSIDE_REGISTRATION",
                    f"Классы {', '.join(map(str, extra))} не входят в регистрацию товарного знака",
                    ART_1489_1,
                )
        if not terms.quality_control:
            add(
                Severity.INFO, "QUALITY_CONTROL", "Стоит закрепить требования к качеству и порядок контроля", ART_1489_2
            )

    if terms.territory or terms.worldwide:
        territory = "весь мир" if terms.worldwide else str(terms.territory)
    else:
        territory = "вся территория Российской Федерации"
        add(Severity.INFO, "DEFAULT_TERRITORY", "Территория не указана — применяется правило по умолчанию", ART_1235_3)

    right_end = min((o.expires_on for o in terms.objects), default=terms.concluded_on)
    hard_end = min((o.expires_on for o in terms.objects if not o.renewable), default=None)
    if terms.ends_on is None:
        effective_end = add_years(terms.concluded_on, 5)
        add(
            Severity.INFO,
            "DEFAULT_TERM",
            "Срок не определён — договор считается заключённым на пять лет",
            ART_1235_4_DEFAULT,
        )
    else:
        effective_end = terms.ends_on
        if terms.ends_on < terms.concluded_on:
            add(Severity.BLOCKER, "END_BEFORE_START", "Дата окончания раньше даты заключения", ART_1235_4)
    if hard_end is not None and effective_end > hard_end:
        effective_end = hard_end
        add(
            Severity.WARNING,
            "TERM_EXCEEDS_RIGHT",
            f"Срок договора выходит за срок действия права ({hard_end:%d.%m.%Y}); договор прекратится вместе с правом",
            ART_1235_4,
        )
    elif effective_end > right_end:
        add(
            Severity.WARNING,
            "RENEWAL_REQUIRED",
            f"Срок договора выходит за текущий срок действия права ({right_end:%d.%m.%Y}); без продления права договор прекратится",
            ART_1235_4,
        )

    if terms.royalty is RoyaltyKind.NONE:
        whole_term = terms.ends_on is None or terms.ends_on >= right_end
        if (
            terms.exclusive
            and terms.worldwide
            and whole_term
            and terms.licensor.commercial
            and terms.licensee.commercial
            and terms.licensor.kind is PartyKind.LEGAL_ENTITY
            and terms.licensee.kind is PartyKind.LEGAL_ENTITY
        ):
            add(
                Severity.BLOCKER,
                "GRATUITOUS_EXCLUSIVE",
                "Безвозмездная исключительная лицензия недопустима",
                ART_1235_5_1,
            )
    elif not terms.royalty_terms_specified:
        add(
            Severity.BLOCKER,
            "NO_ROYALTY_TERMS",
            "Нет условия о размере вознаграждения или порядке его определения",
            ART_1235_5,
        )

    patents = len(terms.objects) - len(trademarks)
    fee = disposal_registration(trademarks=len(trademarks), patents=patents) if terms.objects else FeeQuote((), ())
    add(Severity.WARNING, "REGISTRATION_REQUIRED", "Предоставление права подлежит регистрации в Роспатенте", ART_1232_6)
    return LicenseReview(
        findings=tuple(findings),
        effective_territory=territory,
        effective_end=effective_end,
        registration_fee=fee,
        basis=tuple(dict.fromkeys(f.basis for f in findings)),
    )
