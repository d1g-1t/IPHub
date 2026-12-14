from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from ip_hub.domain.enums import FeeReduction, PatentKind
from ip_hub.domain.errors import ValidationFailed

SCHEDULE = (
    "Положение о патентных и иных пошлинах, утв. постановлением Правительства РФ от 10.12.2008 № 941 "
    "(ред. постановления от 23.09.2025 № 1459, действует с 04.10.2025)"
)
APPENDIX_1 = f"{SCHEDULE}, приложение № 1"
APPENDIX_2 = f"{SCHEDULE}, приложение № 2"
TM_ADDITIONAL_TERM = f"{SCHEDULE}, п. 11: дополнительный срок 1 месяц при уплате пошлины, увеличенной на 100%"
PATENT_ADDITIONAL_TERM = f"{SCHEDULE}, п. 9: дополнительный срок 12 месяцев при уплате пошлины, увеличенной на 100%"
MAINTENANCE_RULE = (
    f"{SCHEDULE}, п. 10: пошлины за поддержание патента уплачиваются за 5-летние периоды "
    "в течение последнего года предыдущего периода"
)
MAINTENANCE_GRACE = f"{SCHEDULE}, п. 10: дополнительный срок 6 месяцев при уплате пошлин, увеличенных на 50%"
OPEN_LICENSE = f"{SCHEDULE}, п. 20: открытая лицензия уменьшает пошлины за поддержание патента на 50%"

MAX_NICE_CLASS = 45
ITEMS_FREE_PER_CLASS = 10


@dataclass(frozen=True, slots=True)
class NiceClass:
    number: int
    items: int

    def __post_init__(self) -> None:
        if not 1 <= self.number <= MAX_NICE_CLASS:
            raise ValidationFailed(f"Класс МКТУ {self.number} вне диапазона 1–45")
        if self.items < 1:
            raise ValidationFailed(f"В классе {self.number} должна быть хотя бы одна позиция")


def validate_classes(classes: Sequence[NiceClass]) -> tuple[NiceClass, ...]:
    if not classes:
        raise ValidationFailed("Перечень товаров и услуг пуст")
    numbers = [c.number for c in classes]
    if len(set(numbers)) != len(numbers):
        raise ValidationFailed("Классы МКТУ в перечне повторяются")
    return tuple(sorted(classes, key=lambda c: c.number))


@dataclass(frozen=True, slots=True)
class FeeLine:
    code: str
    title: str
    amount: int


@dataclass(frozen=True, slots=True)
class FeeQuote:
    lines: tuple[FeeLine, ...]
    basis: tuple[str, ...]

    @property
    def total(self) -> int:
        return sum(line.amount for line in self.lines)

    def __add__(self, other: "FeeQuote") -> "FeeQuote":
        return FeeQuote(self.lines + other.lines, tuple(dict.fromkeys(self.basis + other.basis)))


def _quote(lines: Iterable[FeeLine], *basis: str) -> FeeQuote:
    return FeeQuote(tuple(lines), (APPENDIX_1, *basis))


def _over(count: int, threshold: int) -> int:
    return max(0, count - threshold)


def _excess_items(classes: Sequence[NiceClass]) -> int:
    return sum(_over(c.items, ITEMS_FREE_PER_CLASS) for c in classes)


def trademark_filing(classes: Sequence[NiceClass]) -> FeeQuote:
    classes = validate_classes(classes)
    n = len(classes)
    return _quote(
        [
            FeeLine("2.1", "Регистрация заявки на товарный знак и формальная экспертиза", 4000 + 1000 * _over(n, 1)),
            FeeLine(
                "2.4",
                "Экспертиза заявленного обозначения",
                13000 + 2500 * _over(n, 1) + 500 * _excess_items(classes),
            ),
        ],
        f"{SCHEDULE}, п. 11: пошлина 2.1 уплачивается одновременно с пошлиной 2.4",
    )


def trademark_registration(classes: Sequence[NiceClass], *, collective: bool = False, paper: bool = False) -> FeeQuote:
    classes = validate_classes(classes)
    n = len(classes)
    if collective:
        line = FeeLine("2.12", "Регистрация коллективного знака и выдача свидетельства", 22000 + 2000 * _over(n, 5))
    else:
        line = FeeLine("2.11", "Регистрация товарного знака и выдача свидетельства", 18000 + 2000 * _over(n, 5))
    lines = [line]
    if paper:
        lines.append(FeeLine("2.14", "Выдача свидетельства на бумажном носителе", 3000))
    return _quote(lines)


def trademark_renewal(
    classes: Sequence[NiceClass], *, collective: bool = False, paper: bool = False, grace: bool = False
) -> FeeQuote:
    classes = validate_classes(classes)
    n = len(classes)
    paper_fee = 3000 if paper else 0
    if collective:
        line = FeeLine(
            "2.23",
            "Продление срока действия исключительного права на коллективный знак",
            30000 + 2000 * _over(n, 5) + paper_fee,
        )
    else:
        line = FeeLine(
            "2.22",
            "Продление срока действия исключительного права на товарный знак",
            22000 + 2000 * _over(n, 5) + 500 * _excess_items(classes) + paper_fee,
        )
    lines = [line]
    if grace:
        lines.append(FeeLine("2.25", "Ходатайство о дополнительном 6-месячном сроке для подачи заявления", 3000))
    return _quote(lines)


TM_ADDITIONAL_TERM_CODES = frozenset({"2.1", "2.2", "2.3", "2.4", "2.11", "2.12", "2.13"})
PATENT_ADDITIONAL_TERM_CODES = frozenset({"1.1", "1.2", "1.3", "1.4", "1.17"})


def with_additional_term(quote: FeeQuote) -> FeeQuote:
    lines = []
    basis = list(quote.basis)
    for line in quote.lines:
        if line.code in TM_ADDITIONAL_TERM_CODES:
            lines.append(FeeLine(line.code, f"{line.title} (дополнительный срок, +100%)", line.amount * 2))
            basis.append(TM_ADDITIONAL_TERM)
        elif line.code in PATENT_ADDITIONAL_TERM_CODES:
            lines.append(FeeLine(line.code, f"{line.title} (дополнительный срок, +100%)", line.amount * 2))
            basis.append(PATENT_ADDITIONAL_TERM)
        else:
            lines.append(line)
    return FeeQuote(tuple(lines), tuple(dict.fromkeys(basis)))


def trademark_extension(months: int) -> FeeQuote:
    if not 1 <= months <= 6:
        raise ValidationFailed("Срок продлевается на 1–6 месяцев", basis="п. 4 ст. 1497 ГК РФ")
    return _quote([FeeLine("2.7.1", f"Продление срока ответа на запрос на {months} мес.", 3000 * months)])


TM_OBJECTION_FEES = {
    "2.28.1": ("Возражение против отказа в принятии заявки к рассмотрению", 6000),
    "2.28.2": ("Возражение против решения по результатам экспертизы обозначения", 9000),
    "2.28.3": ("Возражение против признания заявки отозванной", 5000),
    "2.28.4": ("Возражение против предоставления правовой охраны товарному знаку", 14000),
    "2.28.9": (
        "Возражение в связи с признанием регистрации злоупотреблением правом или недобросовестной конкуренцией",
        8000,
    ),
}


def trademark_objection(code: str) -> FeeQuote:
    if code not in TM_OBJECTION_FEES:
        raise ValidationFailed(f"Неизвестный вид возражения: {code}")
    title, amount = TM_OBJECTION_FEES[code]
    return _quote([FeeLine(code, title, amount)])


REDUCED = {
    "1.1": {
        FeeReduction.AUTHOR_PRIVILEGED: (400, 100),
        FeeReduction.SOLE_AUTHOR: (1000, 250),
        FeeReduction.SMALL_BUSINESS: (1400, 350),
    },
    "1.2": {
        FeeReduction.AUTHOR_PRIVILEGED: (200, 100),
        FeeReduction.SOLE_AUTHOR: (500, 250),
        FeeReduction.SMALL_BUSINESS: (700, 350),
    },
    "1.3": {
        FeeReduction.AUTHOR_PRIVILEGED: (200, 100),
        FeeReduction.SOLE_AUTHOR: (500, 250),
        FeeReduction.SMALL_BUSINESS: (700, 350),
    },
    "1.8": {
        FeeReduction.AUTHOR_PRIVILEGED: (1400, 1000),
        FeeReduction.SOLE_AUTHOR: (3500, 2500),
        FeeReduction.SMALL_BUSINESS: (4900, 3500),
    },
    "1.9": {
        FeeReduction.AUTHOR_PRIVILEGED: (300, 0),
        FeeReduction.SOLE_AUTHOR: (750, 0),
        FeeReduction.SMALL_BUSINESS: (1050, 0),
    },
    "1.10": {
        FeeReduction.AUTHOR_PRIVILEGED: (300, 130),
        FeeReduction.SOLE_AUTHOR: (750, 325),
        FeeReduction.SMALL_BUSINESS: (1050, 455),
    },
    "1.17": {
        FeeReduction.AUTHOR_PRIVILEGED: (1000, 0),
        FeeReduction.SOLE_AUTHOR: (2500, 0),
        FeeReduction.SMALL_BUSINESS: (3500, 0),
    },
}
FULL = {
    "1.1": (4000, 1000),
    "1.2": (2000, 1000),
    "1.3": (2000, 1000),
    "1.8": (14000, 10000),
    "1.9": (3000, 0),
    "1.10": (3000, 2500),
    "1.17": (10000, 0),
}
TITLES = {
    "1.1": "Регистрация заявки на изобретение и формальная экспертиза",
    "1.2": "Регистрация заявки на полезную модель и формальная экспертиза",
    "1.3": "Регистрация заявки на промышленный образец и формальная экспертиза",
    "1.8": "Экспертиза заявки на изобретение по существу",
    "1.9": "Экспертиза заявки на полезную модель по существу",
    "1.10": "Экспертиза заявки на промышленный образец по существу",
    "1.17": "Регистрация, выдача патента и поддержание в силе с 1-го по 5-й год",
}


def _base(code: str, reduction: FeeReduction) -> tuple[int, int]:
    if reduction is FeeReduction.NONE:
        return FULL[code]
    return REDUCED[code][reduction]


def _line(code: str, reduction: FeeReduction, extra_units: int) -> FeeLine:
    base, per_unit = _base(code, reduction)
    return FeeLine(code, TITLES[code], base + per_unit * extra_units)


def _reduction_basis(reduction: FeeReduction) -> tuple[str, ...]:
    if reduction is FeeReduction.NONE:
        return ()
    return (APPENDIX_2, f"{SCHEDULE}, пп. 14–17: уменьшение предоставляется по ходатайству заявителя")


def patent_filing(
    kind: PatentKind,
    *,
    claims: int = 1,
    independent_claims: int = 1,
    designs: int = 1,
    reduction: FeeReduction = FeeReduction.NONE,
) -> FeeQuote:
    if claims < 1 or independent_claims < 1 or designs < 1 or independent_claims > claims:
        raise ValidationFailed("Некорректное число пунктов формулы или промышленных образцов")
    if kind is PatentKind.INVENTION:
        lines = [_line("1.1", reduction, _over(claims, 10)), _line("1.8", reduction, _over(independent_claims, 1))]
    elif kind is PatentKind.UTILITY_MODEL:
        lines = [_line("1.2", reduction, _over(claims, 10)), _line("1.9", reduction, 0)]
    else:
        lines = [_line("1.3", reduction, _over(designs, 1)), _line("1.10", reduction, _over(designs, 1))]
    return _quote(lines, *_reduction_basis(reduction))


def patent_grant(*, reduction: FeeReduction = FeeReduction.NONE, paper: bool = False) -> FeeQuote:
    lines = [_line("1.17", reduction, 0)]
    if paper:
        lines.append(FeeLine("1.18.1", "Выдача патента на бумажном носителе", 3000))
    return _quote(lines, *_reduction_basis(reduction))


ANNUAL_INVENTION_OR_DESIGN = {
    6: 3000,
    7: 4000,
    8: 4000,
    9: 6000,
    10: 6000,
    11: 8000,
    12: 8000,
    13: 11000,
    14: 11000,
    15: 14000,
    16: 14000,
    17: 14000,
    18: 14000,
    19: 18000,
    20: 18000,
    21: 27000,
    22: 27000,
    23: 27000,
    24: 27000,
    25: 27000,
}
ANNUAL_UTILITY_MODEL = {year: ANNUAL_INVENTION_OR_DESIGN[year] for year in range(6, 11)}


def annual_fee_code(kind: PatentKind, year: int) -> str:
    group = "1.20.2" if kind is PatentKind.UTILITY_MODEL else "1.20.1"
    return f"{group}.{year - 5}"


def annual_fee(kind: PatentKind, year: int) -> int:
    table = ANNUAL_UTILITY_MODEL if kind is PatentKind.UTILITY_MODEL else ANNUAL_INVENTION_OR_DESIGN
    if year not in table:
        raise ValidationFailed(f"Годовая пошлина за {year}-й год для {kind.value} не предусмотрена")
    return table[year]


def _rub(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def maintenance_period(
    kind: PatentKind,
    first_year: int,
    *,
    grace: bool = False,
    open_license_from_year: int | None = None,
    last_year: int | None = None,
) -> FeeQuote:
    if first_year < 6 or (first_year - 6) % 5:
        raise ValidationFailed("Период поддержания начинается с 6-го, 11-го, 16-го или 21-го года")
    basis = [MAINTENANCE_RULE]
    lines = []
    final = first_year + 4 if last_year is None else min(first_year + 4, last_year)
    if final < first_year:
        raise ValidationFailed("Последний год периода раньше первого")
    for year in range(first_year, final + 1):
        amount = Decimal(annual_fee(kind, year))
        title = f"Поддержание патента в силе за {year}-й год"
        if open_license_from_year is not None and year >= open_license_from_year:
            amount = amount / 2
            title += " (открытая лицензия, −50%)"
            basis.append(OPEN_LICENSE)
        if grace:
            amount = amount * Decimal("1.5")
            title += " (дополнительный срок, +50%)"
            basis.append(MAINTENANCE_GRACE)
        lines.append(FeeLine(annual_fee_code(kind, year), title, _rub(amount)))
    return _quote(lines, *dict.fromkeys(basis))


def patent_restoration(kind: PatentKind, year_of_petition: int, period_first_year: int) -> FeeQuote:
    restoration = FeeLine(
        "1.21",
        f"Восстановление действия патента (2,5 × годовая пошлина за {year_of_petition}-й год)",
        _rub(Decimal(annual_fee(kind, year_of_petition)) * Decimal("2.5")),
    )
    period = maintenance_period(kind, period_first_year)
    return FeeQuote(
        (restoration, *period.lines),
        (
            APPENDIX_1,
            f"{SCHEDULE}, п. 10 абз. 4: пошлина за период уплачивается одновременно с пошлиной 1.21",
            "п. 1 ст. 1400 ГК РФ",
        ),
    )


def disposal_registration(*, trademarks: int, patents: int, alienation: bool = False, paper: bool = False) -> FeeQuote:
    if trademarks < 0 or patents < 0 or trademarks + patents == 0:
        raise ValidationFailed("В договоре должен быть хотя бы один товарный знак или патент")
    paper_fee = 3000 if alienation and paper else 0
    lines = []
    if trademarks:
        if alienation:
            line = FeeLine(
                "3.11",
                "Регистрация отчуждения права на товарный знак",
                15000 + 13000 * _over(trademarks, 1) + paper_fee,
            )
        else:
            line = FeeLine(
                "3.10",
                "Регистрация предоставления права использования товарного знака",
                15000 + 13000 * _over(trademarks, 1),
            )
        lines.append(line)
    if patents:
        if alienation:
            line = FeeLine("3.2", "Регистрация отчуждения права на патент", 4000 + 2000 * _over(patents, 1) + paper_fee)
        else:
            line = FeeLine(
                "3.1", "Регистрация предоставления права использования по патенту", 4000 + 2000 * _over(patents, 1)
            )
        lines.append(line)
    basis = ["п. 2 ст. 1232 ГК РФ: распоряжение исключительным правом подлежит государственной регистрации"]
    if trademarks and patents:
        basis.append(f"{SCHEDULE}, пп. 7(1), 12: при смешанном предмете пошлины уплачиваются одновременно")
    return _quote(lines, *basis)
