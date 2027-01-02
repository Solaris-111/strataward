"""时间字段解析与状态文案（路线时间契约）。后端2 负责。"""
from __future__ import annotations

import re
from datetime import datetime

TIME_OK = "已提取时间"
TIME_MISSING = "无时间字段，待补录"
TIME_INVALID = "时间字段无法解析，待补录"

# 必须带日期与时间（KML xsd:dateTime / 野外观察时间语义）；拒绝只有日期、周日期等缺少时刻的写法，
# 避免 datetime.fromisoformat 把缺失时刻静默补成 00:00。
_ISO_DATETIME = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:[Zz]|[+-]\d{2}:?\d{2})?$"
)


def normalize_iso(text: str | None) -> str | None:
    """把 ISO 8601 日期时间文本规范化为可读的 isoformat；无法解析返回 None。

    只做格式校验，不补时区、不按电脑时区猜测；缺少时刻的日期串视为无法解析。
    """
    if not isinstance(text, str):
        return None
    raw = text.strip()
    if not raw or not _ISO_DATETIME.match(raw):
        return None
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed.isoformat()


def station_time(value: str | None) -> tuple[str | None, str]:
    """站点时间输入 → (time, time_status)。非法格式抛 ValueError。"""
    if value is None or not value.strip():
        return None, TIME_MISSING
    normalized = normalize_iso(value)
    if normalized is None:
        raise ValueError("时间格式需为 ISO 8601，例如 2026-12-28T08:00:00+08:00")
    return normalized, TIME_OK
