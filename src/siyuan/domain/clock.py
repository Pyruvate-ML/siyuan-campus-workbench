"""时间基准（BR-07：所有对外时间带 +08:00）。"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

TZ = timezone(timedelta(hours=8))


def now() -> datetime:
    return datetime.now(tz=TZ)


def iso(moment: datetime) -> str:
    """统一输出 `2026-11-01T21:30:00+08:00`。"""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=TZ)
    return moment.astimezone(TZ).isoformat(timespec="seconds")


def parse_iso(value: str) -> datetime | None:
    """解析 ISO8601；无时区按 +08:00 处理；无法解析返回 None。"""
    if not isinstance(value, str) or not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=TZ)
    return parsed.astimezone(TZ)


def to_epoch(value: str | None) -> float | None:
    parsed = parse_iso(value) if isinstance(value, str) else None
    return parsed.timestamp() if parsed is not None else None


def today(moment: datetime | None = None) -> date:
    return (moment or now()).date()


def days_between(start: date, end: date) -> int:
    return (end - start).days
