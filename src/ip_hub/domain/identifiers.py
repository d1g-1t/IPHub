from ip_hub.domain.errors import ValidationFailed

INN_10 = (2, 4, 10, 3, 5, 9, 4, 6, 8)
INN_12_A = (7, 2, 4, 10, 3, 5, 9, 4, 6, 8)
INN_12_B = (3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8)


def _control(digits: str, weights: tuple[int, ...]) -> int:
    return sum(int(d) * w for d, w in zip(digits, weights, strict=False)) % 11 % 10


def is_valid_inn(value: str) -> bool:
    if not value.isdigit() or not value.isascii():
        return False
    if len(value) == 10:
        return _control(value, INN_10) == int(value[9])
    if len(value) == 12:
        return _control(value, INN_12_A) == int(value[10]) and _control(value, INN_12_B) == int(value[11])
    return False


def is_valid_ogrn(value: str) -> bool:
    if not value.isdigit() or not value.isascii():
        return False
    if len(value) == 13:
        return int(value[:12]) % 11 % 10 == int(value[12])
    if len(value) == 15:
        return int(value[:14]) % 13 % 10 == int(value[14])
    return False


def ensure_inn(value: str | None) -> str | None:
    if value is not None and not is_valid_inn(value):
        raise ValidationFailed("ИНН не прошёл проверку контрольных цифр")
    return value


def ensure_ogrn(value: str | None) -> str | None:
    if value is not None and not is_valid_ogrn(value):
        raise ValidationFailed("ОГРН (ОГРНИП) не прошёл проверку контрольной цифры")
    return value


def complete_inn10(prefix: str) -> str:
    return prefix + str(_control(prefix, INN_10))


def complete_ogrn13(prefix: str) -> str:
    return prefix + str(int(prefix) % 11 % 10)
