"""Shared input checks for the offline commerce planning scripts."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


class InputError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise InputError(message)


def obj(value, label):
    require(isinstance(value, dict), f"{label} 必须是对象")
    return value


def array(value, label):
    require(isinstance(value, list), f"{label} 必须是列表")
    return value


def text(value, label, limit, required=True):
    require(isinstance(value, str), f"{label} 必须是文本")
    value = value.strip()
    # The website uses JavaScript string.length (UTF-16 code units).
    require(not required or value, f"{label} 不能为空")
    require(len(value.encode("utf-16-le")) // 2 <= limit, f"{label} 超过 {limit} 字，请精简")
    return value


def choice(value, choices, label):
    require(isinstance(value, str) and value in choices, f"{label} 应为 {', '.join(choices)}")
    return value


def identifier(value, label):
    value = text(value, label, 64)
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value), f"{label} 仅接受英文字母、数字、下划线和连字符")
    return value


def indexed(items, label):
    result = {}
    for item in array(items, label):
        item = obj(item, label)
        key = identifier(item.get("id"), f"{label}.id")
        require(key not in result, f"{label} 中 ID 重复：{key}")
        result[key] = item
    return result


def references(values, index, label):
    result = []
    for value in array(values, label):
        key = identifier(value, label)
        require(key in index, f"{label} 引用了不存在的 ID：{key}")
        require(key not in result, f"{label} 重复引用：{key}")
        result.append(key)
    return result


def iso_date(value, label):
    value = text(value, label, 10)
    try:
        result = date.fromisoformat(value)
    except ValueError as error:
        raise InputError(f"{label} 请使用 YYYY-MM-DD") from error
    require(result.isoformat() == value, f"{label} 请使用 YYYY-MM-DD")
    return result


def number(value, label, allow_negative=False):
    require(isinstance(value, (str, int, Decimal)) and not isinstance(value, bool), f"{label} 必须是十进制数字")
    try:
        result = Decimal(value)
    except (InvalidOperation, ValueError) as error:
        raise InputError(f"{label} 数字格式不正确") from error
    require(result.is_finite(), f"{label} 必须是有限数字")
    require(allow_negative or result >= 0, f"{label} 不得为负")
    return result


def decimal_text(value):
    return format(value, "f") if value is not None else None


def rounded(value):
    return decimal_text(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if value is not None else None


def ratio(numerator, denominator, multiplier=1):
    if numerator is None or denominator in (None, 0):
        return None
    return numerator / denominator * multiplier

