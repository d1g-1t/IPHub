from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from ip_hub.domain.enums import CaseStage, CompensationMethod, Forum, PartyKind, Remedy
from ip_hub.domain.errors import TransitionNotAllowed, ValidationFailed
from ip_hub.domain.terms import Term, term_in_days

ART_1252_5_1 = (
    "п. 5.1 ст. 1252 ГК РФ: если стороны — юридические лица или ИП и спор подсуден арбитражному суду, "
    "до иска о возмещении убытков или выплате компенсации обязательна претензия; иск — после отказа "
    "или неполучения ответа в тридцатидневный срок со дня направления претензии"
)
ART_1252_1_1 = "п. 1.1 ст. 1252 ГК РФ: нарушение — незаконное использование одного объекта каким-либо одним способом"
ART_1515_4 = (
    "п. 4 ст. 1515 ГК РФ (ред. 214-ФЗ): компенсация от 10 тыс. до 10 млн руб., либо двукратная стоимость "
    "контрафактных товаров, либо двукратная стоимость права использования товарного знака"
)
ART_1252_1_4 = (
    "п. 4 ст. 1252.1 ГК РФ: несколько объектов в одном контрафактном носителе — твёрдая компенсация "
    "от минимального до двукратного максимального размера; кратная — свыше однократной и не более двукратной стоимости"
)
ART_1252_1_7 = (
    "п. 7 ст. 1252.1 ГК РФ: добросовестный предприниматель-нарушитель — твёрдая компенсация от 10 тыс. "
    "до 500 тыс. руб., кратная — от однократной до двукратной стоимости"
)
TRANSITION_WARNING = (
    "Нарушение совершено до 04.01.2026: ст. 1252.1 и новая редакция п. 4 ст. 1515 (214-ФЗ) могут не применяться, "
    "переходные положения не автоматизированы — проверьте вручную (прежний максимум твёрдой компенсации 5 млн руб.)"
)
REFORM_EFFECTIVE = date(2026, 1, 4)
FZ_289_7_6 = (
    "ч. 6 ст. 7 Федерального закона от 31.07.2025 № 289-ФЗ (в силе с 01.10.2026): правообладатель вправе обратиться "
    "к оператору с заявлением о прекращении размещения на посреднической цифровой платформе информации, "
    "нарушающей исключительное право; срок рассмотрения законом не установлен"
)
FZ_289_EFFECTIVE = date(2026, 10, 1)
PLATFORM_RULES = "до 01.10.2026 Закон № 289-ФЗ не действовал — обращение подаётся по правилам площадки"
FIXED_MIN = 10_000
FIXED_MAX = 10_000_000
GOOD_FAITH_MAX = 500_000
CLAIM_ANSWER_DAYS = 30
CLAIM_FREE_REMEDIES = frozenset({Remedy.RECOGNITION, Remedy.INJUNCTION, Remedy.SEIZURE, Remedy.PUBLICATION})
BUSINESS = frozenset({PartyKind.LEGAL_ENTITY, PartyKind.ENTREPRENEUR})


@dataclass(frozen=True, slots=True)
class ClaimRequirement:
    required: bool
    answer_term: Term | None
    earliest_suit: date | None
    basis: tuple[str, ...]


def claim_requirement(
    holder: PartyKind,
    infringer: PartyKind,
    forum: Forum,
    remedies: frozenset[Remedy],
    claim_sent_on: date | None = None,
    contract_days: int | None = None,
) -> ClaimRequirement:
    if not remedies:
        raise ValidationFailed("Укажите хотя бы одно требование")
    needs = (
        holder in BUSINESS
        and infringer in BUSINESS
        and forum is Forum.ARBITRAZH
        and bool(remedies - CLAIM_FREE_REMEDIES)
    )
    if not needs:
        return ClaimRequirement(False, None, None, (ART_1252_5_1,))
    if claim_sent_on is None:
        return ClaimRequirement(True, None, None, (ART_1252_5_1,))
    days = CLAIM_ANSWER_DAYS if contract_days is None else contract_days
    if days < 1:
        raise ValidationFailed("Договорный срок ответа на претензию должен быть положительным")
    answer = term_in_days(claim_sent_on, days, ART_1252_5_1)
    return ClaimRequirement(True, answer, answer.ends_on + timedelta(days=1), (ART_1252_5_1,))


@dataclass(frozen=True, slots=True)
class CompensationRange:
    method: CompensationMethod
    minimum: Decimal
    maximum: Decimal
    minimum_exclusive: bool
    basis: tuple[str, ...]
    warnings: tuple[str, ...]


def compensation_range(
    method: CompensationMethod,
    *,
    infringement_on: date,
    base_value: Decimal | None = None,
    objects_in_one_item: int = 1,
    good_faith_entrepreneur: bool = False,
) -> CompensationRange:
    if objects_in_one_item < 1:
        raise ValidationFailed("Количество объектов в носителе должно быть не меньше одного")
    warnings = (TRANSITION_WARNING,) if infringement_on < REFORM_EFFECTIVE else ()
    if method is CompensationMethod.FIXED:
        if base_value is not None:
            raise ValidationFailed("Для твёрдой компенсации стоимость не указывается")
        if good_faith_entrepreneur:
            return CompensationRange(
                method, Decimal(FIXED_MIN), Decimal(GOOD_FAITH_MAX), False, (ART_1252_1_7,), warnings
            )
        if objects_in_one_item > 1:
            return CompensationRange(
                method, Decimal(FIXED_MIN), Decimal(FIXED_MAX * 2), False, (ART_1515_4, ART_1252_1_4), warnings
            )
        return CompensationRange(method, Decimal(FIXED_MIN), Decimal(FIXED_MAX), False, (ART_1515_4,), warnings)
    if base_value is None or base_value <= 0:
        raise ValidationFailed("Для кратной компенсации нужна положительная стоимость товаров или права")
    if good_faith_entrepreneur:
        return CompensationRange(method, base_value, base_value * 2, False, (ART_1252_1_7,), warnings)
    if objects_in_one_item > 1:
        return CompensationRange(method, base_value, base_value * 2, True, (ART_1515_4, ART_1252_1_4), warnings)
    return CompensationRange(method, base_value * 2, base_value * 2, False, (ART_1515_4,), warnings)


def infringement_count(objects: int, methods: int) -> int:
    if objects < 1 or methods < 1:
        raise ValidationFailed("Нужен хотя бы один объект и один способ использования")
    return objects * methods


TRANSITIONS: dict[CaseStage, frozenset[CaseStage]] = {
    CaseStage.DETECTED: frozenset({CaseStage.EVIDENCE, CaseStage.CLOSED}),
    CaseStage.EVIDENCE: frozenset({CaseStage.CLAIM_SENT, CaseStage.LAWSUIT, CaseStage.CLOSED}),
    CaseStage.CLAIM_SENT: frozenset({CaseStage.SETTLEMENT, CaseStage.LAWSUIT, CaseStage.CLOSED}),
    CaseStage.SETTLEMENT: frozenset({CaseStage.LAWSUIT, CaseStage.CLOSED}),
    CaseStage.LAWSUIT: frozenset({CaseStage.SETTLEMENT, CaseStage.CLOSED}),
    CaseStage.CLOSED: frozenset(),
}


def check_transition(
    current: CaseStage,
    target: CaseStage,
    *,
    today: date,
    requirement: ClaimRequirement,
    claim_answered_with_refusal: bool = False,
) -> None:
    if target not in TRANSITIONS[current]:
        raise TransitionNotAllowed(f"Переход {current} → {target} не допускается")
    if target is not CaseStage.LAWSUIT or not requirement.required:
        return
    if requirement.earliest_suit is None:
        raise TransitionNotAllowed("Сначала направьте претензию", basis=ART_1252_5_1)
    if today < requirement.earliest_suit and not claim_answered_with_refusal:
        raise TransitionNotAllowed(
            f"Иск можно подать не ранее {requirement.earliest_suit:%d.%m.%Y} либо после отказа в претензии",
            basis=ART_1252_5_1,
        )


def takedown_basis(sent_on: date) -> list[str]:
    return [FZ_289_7_6] if sent_on >= FZ_289_EFFECTIVE else [PLATFORM_RULES]
