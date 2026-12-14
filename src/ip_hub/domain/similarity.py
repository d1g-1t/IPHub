import re
from collections.abc import Callable
from dataclasses import dataclass

from rapidfuzz import fuzz

from ip_hub.domain.enums import AlertSeverity

CYRILLIC = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "e",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "i",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "h",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "sch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
}
PHONETIC = (
    ("sch", "s"),
    ("ch", "s"),
    ("sh", "s"),
    ("zh", "z"),
    ("ts", "s"),
    ("ph", "f"),
    ("ck", "k"),
    ("qu", "kv"),
    ("x", "ks"),
    ("w", "v"),
    ("c", "k"),
    ("q", "k"),
    ("y", "i"),
    ("j", "i"),
    ("h", ""),
)
VOWELS = re.compile(r"[aeiou]")
REPEATS = re.compile(r"(.)\1+")
NON_ALNUM = re.compile(r"[^a-z0-9]")
SCREENING_NOTICE = (
    "Автоматическая оценка — только скрининг для приоритизации. Сходство до степени смешения "
    "устанавливает Роспатент или суд (п. 6 ст. 1483, ст. 1484 ГК РФ)"
)


def transliterate(text: str) -> str:
    return "".join(CYRILLIC.get(ch, ch) for ch in text.lower())


def normalize(text: str) -> str:
    return NON_ALNUM.sub("", transliterate(text))


def skeleton(text: str) -> str:
    value = normalize(text)
    for source, target in PHONETIC:
        value = value.replace(source, target)
    value = REPEATS.sub(r"\1", value)
    if not value:
        return value
    return value[0] + VOWELS.sub("", value[1:])


@dataclass(frozen=True, slots=True)
class SimilarityScore:
    textual: float
    phonetic: float
    classes: float
    score: float
    severity: AlertSeverity
    notice: str = SCREENING_NOTICE


def class_overlap(left: frozenset[int], right: frozenset[int]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


TOKEN = re.compile(r"[\w]+")
UNKNOWN_GOODS_FACTOR = 0.9


def _variants(text: str) -> list[str]:
    tokens = [normalize(t) for t in TOKEN.findall(text)]
    return [v for v in dict.fromkeys([normalize(text), *tokens]) if v]


def _best(left: list[str], right: list[str], prepare: Callable[[str], str]) -> float:
    best = 0.0
    for a in left:
        for b in right:
            pa, pb = prepare(a), prepare(b)
            if pa and pb:
                best = max(best, fuzz.ratio(pa, pb) / 100)
    return best


def compare(
    mark: str, candidate: str, mark_classes: frozenset[int], candidate_classes: frozenset[int]
) -> SimilarityScore:
    left, right = _variants(mark), _variants(candidate)
    textual = _best(left, right, str)
    if left and right and (left[0] in right[0] or right[0] in left[0]):
        textual = max(textual, 0.85)
    phonetic = _best(left, right, skeleton)
    name_score = max(textual, (textual + phonetic) / 2)
    if not candidate_classes or not mark_classes:
        overlap = 0.0
        score = round(name_score * UNKNOWN_GOODS_FACTOR, 4)
    else:
        overlap = class_overlap(mark_classes, candidate_classes)
        score = round(name_score * (0.6 + 0.4 * overlap) if overlap else name_score * 0.5, 4)
    if score >= 0.8:
        severity = AlertSeverity.HIGH
    elif score >= 0.6:
        severity = AlertSeverity.MEDIUM
    else:
        severity = AlertSeverity.LOW
    return SimilarityScore(round(textual, 4), round(phonetic, 4), round(overlap, 4), score, severity)
