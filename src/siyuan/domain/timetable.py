"""课表领域规则（接口设计 §4.6，REQ-021～023，BR-05）。"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from .clock import TZ, parse_iso

# 缺省作息（ISS-012：需按学校实际作息核对后由设置页覆盖）
DEFAULT_PERIOD_PROFILE: dict = {
    "summer": {
        "1": ["08:00", "08:50"],
        "2": ["09:00", "09:50"],
        "3": ["10:10", "11:00"],
        "4": ["11:10", "12:00"],
        "5": ["14:30", "15:20"],
        "6": ["15:30", "16:20"],
        "7": ["16:30", "17:20"],
        "8": ["17:30", "18:20"],
        "9": ["19:10", "20:00"],
        "10": ["20:10", "21:00"],
        "11": ["21:10", "22:00"],
    },
    "winter": {
        "1": ["08:00", "08:50"],
        "2": ["09:00", "09:50"],
        "3": ["10:10", "11:00"],
        "4": ["11:10", "12:00"],
        "5": ["14:00", "14:50"],
        "6": ["15:00", "15:50"],
        "7": ["16:10", "17:00"],
        "8": ["17:10", "18:00"],
        "9": ["19:00", "19:50"],
        "10": ["20:00", "20:50"],
        "11": ["21:00", "21:50"],
    },
    "switch": [],
}

MAX_WEEKS_FALLBACK = 30


class WeeksError(ValueError):
    """周次无法解析 —— 该行失败，不猜测（接口设计 §5.1）。"""


def parse_weeks_mask(mask: str, total_weeks: int | None = None) -> list[int]:
    """SKZC 位掩码：第 i 位为 1 表示第 i+1 周。

    含 0/1 以外字符 → 失败；置位超过 totalWeeks（未知时上限 30）→ 失败，不截断。
    """
    if not isinstance(mask, str) or not mask:
        raise WeeksError("周次位掩码为空")
    text = mask.strip()
    if re.search(r"[^01]", text):
        raise WeeksError("周次位掩码含非 0/1 字符")
    limit = total_weeks or MAX_WEEKS_FALLBACK
    weeks = [index + 1 for index, bit in enumerate(text) if bit == "1"]
    if weeks and weeks[-1] > limit:
        raise WeeksError(f"周次超出学期周数 {limit}")
    return weeks


_RANGE_RE = re.compile(r"(\d+)\s*(?:-\s*(\d+))?\s*周?")


def parse_weeks_text(text: str) -> list[int]:
    """ZCMC 展示串回退解析，如 `1-8周`、`1-8,10-12周`、`1-16周`。"""
    if not isinstance(text, str) or not text.strip():
        raise WeeksError("周次展示串为空")
    cleaned = text.replace("（", "(").replace("）", ")")
    cleaned = re.sub(r"\([^)]*\)", "", cleaned)
    weeks: set[int] = set()
    for chunk in re.split(r"[,，、\s]+", cleaned):
        if not chunk:
            continue
        match = _RANGE_RE.fullmatch(chunk.strip())
        if not match:
            continue
        start = int(match.group(1))
        end = int(match.group(2)) if match.group(2) else start
        if start <= 0 or end < start:
            raise WeeksError("周次区间非法")
        weeks.update(range(start, end + 1))
    if not weeks:
        raise WeeksError("周次展示串无法解析")
    return sorted(weeks)


def resolve_week(day: int, period_start: int, period_end: int, weeks: list[int]) -> dict:
    return {
        "day": day,
        "periodStart": period_start,
        "periodEnd": period_end,
        "weeks": weeks,
    }


def current_week(start: date | None, total_weeks: int | None, moment: datetime) -> int | None:
    """startDate 未知或不在学期内 → None（接口设计 §4.6）。"""
    if start is None:
        return None
    today = moment.astimezone(TZ).date()
    offset = (today - start).days
    if offset < 0:
        return None
    week = offset // 7 + 1
    if total_weeks and week > total_weeks:
        return None
    return week


def week_start(start: date | None, week: int) -> date | None:
    if start is None:
        return None
    return start + timedelta(days=7 * (week - 1))


def active_profile_name(profile: dict, day: date) -> str:
    switches = profile.get("switch") or []
    chosen = "summer"
    latest: date | None = None
    for item in switches:
        from_date = parse_iso(str(item.get("from", "")))
        if from_date is None:
            continue
        item_date = from_date.date()
        if item_date <= day and (latest is None or item_date > latest):
            latest = item_date
            chosen = item.get("profile") or "summer"
    return chosen


def periods_for(profile: dict, day: date) -> list[dict]:
    name = active_profile_name(profile, day)
    table = profile.get(name) or DEFAULT_PERIOD_PROFILE[name]
    result = []
    for key in sorted(table, key=lambda k: int(k)):
        start, end = table[key]
        result.append({"no": int(key), "start": start, "end": end})
    return result


def build_timetable(
    payload: dict,
    moment: datetime,
    semester_start: dict | None = None,
    period_profile: dict | None = None,
) -> dict:
    semester = payload.get("semester") or {}
    code = semester.get("code")
    start_date, total_weeks, source = resolve_semester_start(semester, semester_start)

    weeks = total_weeks if isinstance(total_weeks, int) else None
    slots = []
    for slot in payload.get("slots") or []:
        weeks_list = slot.get("weeks") or []
        slots.append(
            {
                "courseKey": f"kch:{slot.get('kch')}",
                "day": slot.get("day"),
                "periodStart": slot.get("periodStart"),
                "periodEnd": slot.get("periodEnd"),
                "room": slot.get("room"),
                "teacher": slot.get("teacher"),
                "weeks": sorted(weeks_list),
                "weeksText": slot.get("weeksText"),
            }
        )
    return {
        "capturedAt": payload.get("capturedAt"),
        "semester": {
            "code": code,
            "startDate": start_date.isoformat() if start_date else None,
            "startDateSource": source,
            "totalWeeks": weeks,
            "currentWeek": current_week(start_date, weeks, moment),
        },
        "periods": periods_for(period_profile or DEFAULT_PERIOD_PROFILE, moment.date()),
        "slots": slots,
    }


# --------------------------------------------------------------- 设置生效规则
def resolve_semester_start(
    snapshot_semester: dict | None, manual: dict | None
) -> tuple[date | None, int | None, str | None]:
    """学期开始日生效规则（接口设计 §4.8）：校历优先，其次本人填写值。

    返回 `(startDate, totalWeeks, source)`，`source` 为 `calendar` / `manual` / `None`。
    本人填写值必须带学期代码且与快照一致才生效；换学期后自动失效但不改写数据库。
    """
    snapshot = snapshot_semester or {}
    code = snapshot.get("code")
    calendar_start = _parse_date(snapshot.get("startDate"))
    calendar_weeks = snapshot.get("totalWeeks")
    if calendar_start is not None:
        return calendar_start, calendar_weeks, "calendar"
    if manual and code and manual.get("code") == code:
        manual_start = _parse_date(manual.get("startDate"))
        if manual_start is not None:
            weeks = manual.get("totalWeeks")
            return manual_start, weeks if weeks is not None else calendar_weeks, "manual"
    return None, calendar_weeks, None


def semester_state(
    snapshot_semester: dict | None, manual: dict | None, is_local: bool
) -> dict:
    """`Settings.semester`（接口设计 §4.8）。"""
    snapshot = snapshot_semester or {}
    code = snapshot.get("code")
    start_date, total_weeks, source = resolve_semester_start(snapshot, manual)
    manual_block = None
    if manual:
        if not code or manual.get("code") != code:
            manual_state = "expired"
        elif source == "calendar":
            manual_state = "overridden"
        elif source == "manual":
            manual_state = "active"
        else:
            manual_state = "expired"
        manual_block = {
            "code": manual.get("code"),
            "startDate": manual.get("startDate"),
            "totalWeeks": manual.get("totalWeeks"),
            "updatedAt": manual.get("updatedAt"),
            "state": manual_state,
        }
    return {
        "code": code,
        "effective": {
            "startDate": start_date.isoformat() if start_date else None,
            "totalWeeks": total_weeks,
            "source": source,
        },
        "manual": manual_block,
        "editable": bool(is_local and code and source != "calendar"),
    }


def profile_state(raw: dict | None, updated_at: str | None, moment: datetime) -> dict:
    """`Settings.periodProfile`：缺省 / 自定义与当天生效作息。"""
    value = raw or DEFAULT_PERIOD_PROFILE
    return {
        "value": value,
        "source": "custom" if raw else "default",
        "active": active_profile_name(value, moment.astimezone(TZ).date()),
        "updatedAt": updated_at if raw else None,
    }


_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_PERIOD_KEY_RE = re.compile(r"^[1-9]$|^1[0-6]$")
MAX_PERIODS = 16
MAX_SWITCHES = 8


def validate_period_profile(payload: object) -> list[dict]:
    """作息校验，返回**全部**出错位置的 `fields`（接口设计 §4.8）。"""
    if not isinstance(payload, dict):
        return [{"path": "", "message": "作息必须是对象"}]
    fields: list[dict] = []
    for name in ("summer", "winter"):
        _validate_period_table(name, payload.get(name), fields)
    switches = payload.get("switch", [])
    if switches is None:
        switches = []
    if not isinstance(switches, list):
        fields.append({"path": "switch", "message": "切换日期必须是数组"})
    elif len(switches) > MAX_SWITCHES:
        fields.append({"path": "switch", "message": f"切换日期最多 {MAX_SWITCHES} 条"})
    else:
        seen: set[str] = set()
        for index, item in enumerate(switches):
            path = f"switch.{index}"
            if not isinstance(item, dict):
                fields.append({"path": path, "message": "切换日期格式不正确"})
                continue
            from_text = str(item.get("from") or "")
            parsed = _parse_date(from_text)
            if parsed is None:
                fields.append({"path": f"{path}.from", "message": "切换日期格式应为 YYYY-MM-DD"})
            elif from_text in seen:
                fields.append({"path": f"{path}.from", "message": "切换日期重复"})
            else:
                seen.add(from_text)
            if item.get("profile") not in ("summer", "winter"):
                fields.append({"path": f"{path}.profile", "message": "作息只能是 summer / winter"})
    return fields


def _validate_period_table(name: str, table: object, fields: list[dict]) -> None:
    if table is None:
        fields.append({"path": name, "message": f"缺少 {name} 作息"})
        return
    if not isinstance(table, dict):
        fields.append({"path": name, "message": f"{name} 必须是对象"})
        return
    keys = list(table.keys())
    if not keys:
        fields.append({"path": name, "message": f"{name} 至少要有 1 节"})
        return
    if len(keys) > MAX_PERIODS:
        fields.append({"path": name, "message": f"{name} 最多 {MAX_PERIODS} 节"})
        return
    previous_end: str | None = None
    for index, key in enumerate(keys, start=1):
        path = f"{name}.{key}"
        if not _PERIOD_KEY_RE.match(str(key)):
            fields.append({"path": path, "message": "节次必须是从 1 起的连续整数"})
            continue
        if int(key) != index:
            fields.append({"path": path, "message": "节次必须是从 1 起的连续整数"})
            continue
        span = table[key]
        if not isinstance(span, (list, tuple)) or len(span) != 2:
            fields.append({"path": path, "message": "每节需要开始与结束时间"})
            continue
        start, end = str(span[0]), str(span[1])
        if not _TIME_RE.match(start) or not _TIME_RE.match(end):
            fields.append({"path": path, "message": "时间格式应为 HH:MM"})
            continue
        if start >= end:
            fields.append({"path": path, "message": "开始时间必须早于结束时间"})
            continue
        if previous_end is not None and start < previous_end:
            fields.append({"path": path, "message": "早于上一节结束"})
            continue
        previous_end = end


def normalize_period_profile(payload: dict) -> dict:
    """只保留契约字段，`switch` 缺省为空数组。"""
    return {
        "summer": {str(k): [str(v[0]), str(v[1])] for k, v in payload["summer"].items()},
        "winter": {str(k): [str(v[0]), str(v[1])] for k, v in payload["winter"].items()},
        "switch": [
            {"from": str(item["from"]), "profile": str(item["profile"])}
            for item in (payload.get("switch") or [])
        ],
    }


def _parse_date(value: object) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    parsed = parse_iso(value)
    if parsed is not None:
        return parsed.date()
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None
