"""综合服务平台课表适配器（FR-T3，REQ-023）。

接口与字段来自第三方观测（接口设计 §5.1），真实结构由 B 阶段探针复核（ISS-011）。
必需字段缺失或周次无法解析 → 整源 `failed`，不猜测。
"""

from __future__ import annotations

import re

from ..domain.clock import parse_iso
from ..domain.timetable import WeeksError, parse_weeks_mask, parse_weeks_text
from .base import ReadOnlyClient, SourceResult, classify

BASE = "https://ehall.xjtu.edu.cn"
APP_ID = "4770397878132218"
MODULE = "/jwapp/sys/wdkb/modules"


def _rows(payload, key: str | None = None) -> list[dict]:
    """在 `datas.<key>.rows` 或任意 `rows` 中取行列表。"""
    if isinstance(payload, dict):
        datas = payload.get("datas")
        if isinstance(datas, dict):
            buckets = [datas[key]] if key and key in datas else list(datas.values())
            for bucket in buckets:
                if isinstance(bucket, dict) and isinstance(bucket.get("rows"), list):
                    return [row for row in bucket["rows"] if isinstance(row, dict)]
                if isinstance(bucket, list) and bucket and isinstance(bucket[0], dict):
                    return [row for row in bucket if isinstance(row, dict)]
        if isinstance(payload.get("rows"), list):
            return [row for row in payload["rows"] if isinstance(row, dict)]
    return []


def _pick(row: dict, *keys: str):
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return value
    return None


def parse_semester_code(payload) -> str | None:
    for row in _rows(payload):
        code = _pick(row, "DM", "XNXQDM", "XQDM")
        if code:
            return str(code).strip()
    return None


def semester_parts(code: str | None) -> tuple[str | None, str | None]:
    """`2026-2027-1` → (`2026-2027`, `1`)。"""
    if not isinstance(code, str):
        return None, None
    match = re.fullmatch(r"(\d{4}-\d{4})-(\d+)", code.strip())
    if match:
        return match.group(1), match.group(2)
    return None, None


def parse_calendar(payload, semester_code: str | None = None) -> tuple[str | None, int | None]:
    """校历：开学日与总周数。

    实测 `cxjcs.do` 一次返回全部 73 个学期，必须按当前学期（XN + XQ）挑行；
    开学日字段 `XQKSRQ`，总周数字段 `ZJXZC`。识别不到返回空，由设置页兜底（ISS-012）。
    """
    rows = _rows(payload)
    if not rows:
        return None, None

    xn, xq = semester_parts(semester_code)
    picked = None
    if xn and xq:
        for row in rows:
            if str(row.get("XN") or "").strip() == xn and str(row.get("XQ") or "").strip() == xq:
                picked = row
                break
    elif not xn:
        picked = rows[0]

    if picked is None:
        return None, None

    raw_start = _pick(picked, "XQKSRQ", "KSRQ", "startDate", "XQRQ", "KXNY")
    start_date = None
    if raw_start is not None:
        text = str(raw_start).strip()
        parsed = parse_iso(text)
        if parsed is not None:
            start_date = parsed.date().isoformat()
        elif len(text) >= 10 and text[4] in "-/":
            start_date = text[:10].replace("/", "-")
    weeks = _pick(picked, "ZJXZC", "ZXZS", "totalWeeks", "ZS", "JXZS")
    total = int(weeks) if isinstance(weeks, (int, str)) and str(weeks).strip().isdigit() else None
    return start_date, total


def parse_slots(payload, total_weeks: int | None) -> tuple[list[dict], list[dict]]:
    slots: list[dict] = []
    courses: dict[str, dict] = {}
    for row in _rows(payload, "xskcb"):
        kch = _pick(row, "KCH")
        name = _pick(row, "KCM")
        day = _pick(row, "SKXQ")
        start = _pick(row, "KSJC")
        end = _pick(row, "JSJC")
        if not kch or not name or day is None or start is None or end is None:
            raise ValueError("课表必需字段缺失（KCH/KCM/SKXQ/KSJC/JSJC）")
        try:
            day_no = int(str(day).strip())
            period_start = int(str(start).strip())
            period_end = int(str(end).strip())
        except ValueError as exc:
            raise ValueError("课表星期或节次不是数字") from exc
        if not 1 <= day_no <= 7 or period_start < 1 or period_end < period_start:
            raise ValueError("课表星期或节次越界")

        weeks: list[int]
        mask = _pick(row, "SKZC")
        zcmc = _pick(row, "ZCMC")
        try:
            weeks = parse_weeks_mask(str(mask), total_weeks) if mask is not None else []
        except WeeksError:
            weeks = []
        if not weeks:
            try:
                weeks = parse_weeks_text(str(zcmc)) if zcmc is not None else []
            except WeeksError as exc:
                raise ValueError("周次无法解析") from exc
        if not weeks:
            raise ValueError("周次为空")

        kch_text = str(kch).strip()
        courses.setdefault(kch_text, {"kch": kch_text, "name": str(name).strip()})
        slots.append(
            {
                "kch": kch_text,
                "day": day_no,
                "periodStart": period_start,
                "periodEnd": period_end,
                "room": (_pick(row, "JASMC") or None),
                "teacher": (_pick(row, "SKJS") or None),
                "weeks": weeks,
                "weeksText": (str(zcmc) if zcmc is not None else None),
            }
        )
    return list(courses.values()), slots


class TimetableAdapter:
    source = "timetable"

    def __init__(self, transport=None):
        self._transport = transport

    async def fetch(self, session: dict) -> SourceResult:
        client = ReadOnlyClient(cookies=session.get("cookies") or {}, transport=self._transport)
        try:
            await client.get(f"{BASE}/portal/html/select_role.html", params={"appId": APP_ID})
            semester_response = await client.post(f"{BASE}{MODULE}/jshkcb/dqxnxq.do", form_body={})
        except Exception as exc:
            return SourceResult.failed(f"综合服务平台请求失败：{type(exc).__name__}")
        stopped = classify(semester_response)
        if stopped is not None:
            return stopped
        code = parse_semester_code(semester_response.json())
        if not code:
            return SourceResult.failed("当前学期代码缺失")

        try:
            table_response = await client.post(
                f"{BASE}{MODULE}/xskcb/xskcb.do", form_body={"XNXQDM": code}
            )
        except Exception as exc:
            return SourceResult.failed(f"课表请求失败：{type(exc).__name__}")
        stopped = classify(table_response)
        if stopped is not None:
            return stopped

        start_date, total_weeks = None, None
        try:
            calendar_response = await client.post(
                f"{BASE}{MODULE}/jshkcb/cxjcs.do", form_body={"XNXQDM": code}
            )
            if calendar_response.status_code < 400 and not calendar_response.is_redirect:
                start_date, total_weeks = parse_calendar(calendar_response.json(), code)
        except Exception:
            # 校历为尽力而为：失败不阻断课表（ISS-012 由设置页兜底）
            pass

        try:
            courses, slots = parse_slots(table_response.json(), total_weeks)
        except ValueError as exc:
            return SourceResult.failed(f"课表结构变化：{exc}")
        if not slots:
            return SourceResult.failed("课表为空或结构无法识别")

        return SourceResult.ok(
            {
                "semester": {
                    "code": code,
                    "startDate": start_date,
                    "totalWeeks": total_weeks,
                },
                "courses": courses,
                "slots": slots,
            }
        )
