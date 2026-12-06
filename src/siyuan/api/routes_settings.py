"""设置与清除接口（接口设计 v0.2 §3 / §4.8，REQ-002 / 009 / 021 / 022 / 023）。

| 方法 | 路径 | 权限 | 请求 | 成功响应 |
|---|---|---|---|---|
| GET | `/settings` | 设备 | — | 200 `Settings` |
| PUT | `/settings/semester-start` | 本机 | `SemesterStartInput` | 200 `Settings` |
| DELETE | `/settings/semester-start` | 本机 | — | 204 |
| PUT | `/settings/period-profile` | 本机 | `PeriodProfile` | 200 `Settings` |
| DELETE | `/settings/period-profile` | 本机 | — | 204 |
| POST | `/settings/clear` | 本机 | `{"confirm":"CLEAR"}` | 200 `{"cleared": true}` |

学期开始日只是校历接口不可用时的兜底（ISS-012）：校历给出 `startDate` 时优先用校历，
填写值同学期即 `overridden`、换学期即 `expired`（不改写数据库，见 §4.8）。
`DELETE` 幂等；`VALIDATION` 的 `fields` 列出全部出错位置。
"""

from __future__ import annotations

import re
import shutil
from datetime import date

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from ..access import guard
from ..api import errors
from ..domain.clock import iso, now
from ..domain.timetable import (
    normalize_period_profile,
    profile_state,
    semester_state,
    validate_period_profile,
)

router = APIRouter()

CODE_RE = re.compile(r"^(\d{4})-(\d{4})-(\d+)$")


class ClearBody(BaseModel):
    confirm: str


def _settings_body(app, moment, is_local: bool) -> dict:
    """组装 `Settings`（接口设计 §4.8）。"""
    snapshot = app.store.snapshot("timetable")
    semester = ((snapshot or {}).get("payload") or {}).get("semester") or None
    manual_row = app.store.setting_row("semester_start")
    manual = None
    if manual_row and isinstance(manual_row.get("value"), dict):
        manual = dict(manual_row["value"])
        manual["updatedAt"] = manual_row.get("updated_at")
    profile_row = app.store.setting_row("period_profile")
    profile = profile_row.get("value") if profile_row else None
    return {
        "serverTime": iso(moment),
        "semester": semester_state(semester, manual, is_local),
        "periodProfile": profile_state(
            profile if isinstance(profile, dict) else None,
            (profile_row or {}).get("updated_at"),
            moment,
        ),
    }


@router.get("/settings")
async def read_settings(
    request: Request, identity: guard.Identity = Depends(guard.require_device)
) -> dict:
    return _settings_body(request.app.state, now(), identity.is_local)


@router.put("/settings/semester-start", dependencies=[Depends(guard.require_local)])
async def write_semester_start(request: Request) -> dict:
    app = request.app.state
    payload = await _read_json(request)
    moment = now()

    fields: list[dict] = []
    start_text = payload.get("startDate")
    parsed = _parse_date(start_text)
    if parsed is None:
        fields.append({"path": "startDate", "message": "学期开始日期格式应为 YYYY-MM-DD"})
    elif parsed.weekday() != 0:
        fields.append({"path": "startDate", "message": "学期开始日期应为周一"})

    total_weeks = payload.get("totalWeeks")
    if total_weeks is not None and (
        isinstance(total_weeks, bool)
        or not isinstance(total_weeks, int)
        or not 1 <= total_weeks <= 30
    ):
        fields.append({"path": "totalWeeks", "message": "总周数应为 1–30 的整数"})

    code = payload.get("code")
    if code is not None and not isinstance(code, str):
        fields.append({"path": "code", "message": "学期代码必须是字符串"})

    if isinstance(code, str):
        matched = CODE_RE.match(code.strip())
        if matched and parsed is not None:
            allowed = {matched.group(1), matched.group(2)}
            if str(parsed.year) not in allowed:
                fields.append(
                    {"path": "startDate", "message": "学期开始日期不在该学年范围内"}
                )

    if fields:
        raise errors.validation(fields[0]["message"], fields)

    snapshot = app.store.snapshot("timetable")
    semester = ((snapshot or {}).get("payload") or {}).get("semester") or {}
    snapshot_code = semester.get("code")
    if snapshot is None or not snapshot_code:
        raise errors.conflict("SEMESTER_UNKNOWN", "还没有课表快照，无法确定是哪个学期")
    if isinstance(code, str) and code.strip() and code.strip() != snapshot_code:
        raise errors.conflict("SEMESTER_MISMATCH", "学期已变化，请刷新后再填写")
    if semester.get("startDate"):
        raise errors.conflict("SEMESTER_FROM_CALENDAR", "校历已给出学期开始日，无需填写")

    max_slot_weeks = _max_slot_weeks((snapshot or {}).get("payload") or {})
    if isinstance(total_weeks, int) and max_slot_weeks and total_weeks < max_slot_weeks:
        raise errors.validation(
            "总周数小于课表中最长的周次，会有课落在学期之外",
            [
                {
                    "path": "totalWeeks",
                    "message": f"总周数不能小于课表中最大的周次 {max_slot_weeks}",
                }
            ],
        )

    app.store.set_setting(
        "semester_start",
        {
            "code": snapshot_code,
            "startDate": parsed.isoformat(),
            "totalWeeks": total_weeks,
        },
    )
    return _settings_body(app, moment, True)


@router.delete(
    "/settings/semester-start",
    status_code=204,
    dependencies=[Depends(guard.require_local)],
)
async def clear_semester_start(request: Request) -> Response:
    """删除本人填写的开始日，回到只信校历的状态（幂等）。"""
    request.app.state.store.delete_setting("semester_start")
    return Response(status_code=204)


@router.put("/settings/period-profile", dependencies=[Depends(guard.require_local)])
async def write_period_profile(request: Request) -> dict:
    app = request.app.state
    payload = await _read_json(request)
    fields = validate_period_profile(payload)
    if fields:
        raise errors.validation(fields[0]["message"], fields)
    app.store.set_setting("period_profile", normalize_period_profile(payload))
    return _settings_body(app, now(), True)


@router.delete(
    "/settings/period-profile",
    status_code=204,
    dependencies=[Depends(guard.require_local)],
)
async def clear_period_profile(request: Request) -> Response:
    """删除自定义作息，回到程序缺省作息（幂等）。"""
    request.app.state.store.delete_setting("period_profile")
    return Response(status_code=204)


@router.post("/settings/clear", dependencies=[Depends(guard.require_local)])
async def clear_all(request: Request) -> dict:
    body = await _read_json(request)
    if body.get("confirm") != "CLEAR":
        raise errors.validation("confirm 必须为 CLEAR")
    app = request.app.state
    # 先停在途采集：否则采集中途写入会把旧数据带回来（REQ-009）
    await app.collector.abort()
    app.vault.clear()
    # 本机保存的学号密码必须一起消失，否则「清除」只是把会话删了（ISS-DS-124）
    credentials = getattr(app, "credentials", None)
    if credentials is not None:
        credentials.clear()
    app.store.clear_all()
    app.store.wipe_database_files()
    shutil.rmtree(app.config.log_dir, ignore_errors=True)
    return {"cleared": True}


def _max_slot_weeks(payload: dict) -> int | None:
    weeks: list[int] = []
    for slot in payload.get("slots") or []:
        weeks.extend(int(value) for value in (slot.get("weeks") or []) if isinstance(value, int))
    return max(weeks) if weeks else None


def _parse_date(value: object) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


async def _read_json(request: Request) -> dict:
    raw = await request.body()
    if not raw:
        return {}
    try:
        payload = await request.json()
    except ValueError as exc:
        raise errors.validation("请求体不是合法 JSON") from exc
    return payload if isinstance(payload, dict) else {}
