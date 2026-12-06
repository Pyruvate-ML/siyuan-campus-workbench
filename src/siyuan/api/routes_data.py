"""数据类接口（接口设计 §3 / §4.2）。

数据接口始终 200：外部源失败体现在 `sources[].state` 与对应模块的 null 或旧快照。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from .. import config
from ..access import guard
from ..api import errors
from ..domain.assignments import build_assignments
from ..domain.courses import align_courses
from ..domain.clock import iso, now
from ..domain.seats import build_floor_seats, build_library_summary
from ..domain.timetable import DEFAULT_PERIOD_PROFILE, build_timetable

router = APIRouter()


def _state(request: Request):
    return request.app.state


@router.get("/access")
async def access_info(request: Request) -> dict:
    identity = guard.resolve(request)
    app = _state(request)
    return {
        "isLocal": identity.is_local,
        "lanEnabled": app.config.lan,
        "paired": identity.kind == "device",
        # 演示模式视为已登录：没有真实会话可建立，也不该出现登录表单（REQ-010）
        "session": "active" if app.config.demo else app.vault.session_state(config.SOURCES),
    }


@router.get("/status", dependencies=[Depends(guard.require_device)])
async def status(request: Request) -> dict:
    return _state(request).collector.status_info()


@router.get("/health", dependencies=[Depends(guard.require_device)])
async def health(request: Request) -> dict:
    app = _state(request)
    body = app.collector.status_info()
    body.update({"ok": True, "version": config.VERSION})
    return body


def _aggregate(app, moment) -> dict:
    store = app.store
    lms = store.snapshot("lms")
    library = store.snapshot("library")
    timetable = store.snapshot("timetable")

    tt_payload = (timetable or {}).get("payload") or {}
    lms_payload = (lms or {}).get("payload") or {}

    slot_teachers: dict[str, set[str]] = {}
    for slot in tt_payload.get("slots") or []:
        kch = slot.get("kch")
        teacher = slot.get("teacher")
        if kch and teacher:
            names = {part.strip() for part in str(teacher).replace("、", ",").split(",") if part.strip()}
            slot_teachers.setdefault(str(kch), set()).update(names)

    courses, course_keys = align_courses(
        lms_payload.get("courses") or [], tt_payload.get("courses") or [], slot_teachers
    )
    course_names = {
        str(course.get("id")): course.get("name")
        for course in (lms_payload.get("courses") or [])
        if course.get("id") is not None
    }
    course_urls = {
        str(course.get("id")): course.get("url")
        for course in (lms_payload.get("courses") or [])
        if course.get("id") is not None and course.get("url")
    }

    # 全课程完成度（REQ-015）：适配器只在「覆盖完整 + 状态已知」时给 complete 行，
    # 其余保持 unknown（前端不渲染，避免出现「已交 0/1」这类误导数字）。
    # 行内若只给 courseId（适配器/演示），在此换成课程键，domain 只认 courseKey。
    completion_rows = []
    for row in lms_payload.get("courseCompletion") or []:
        if not isinstance(row, dict):
            continue
        item = dict(row)
        if not item.get("courseKey") and item.get("courseId") is not None:
            item["courseKey"] = course_keys.get(str(item["courseId"]))
        completion_rows.append(item)

    assignments = None
    if lms is not None:
        assignments = build_assignments(
            lms_payload.get("assignments", lms_payload.get("todos")) or [],
            course_names,
            course_keys,
            moment,
            lms["captured_at"],
            course_urls,
            completion_rows,
        )

    library_summary = None
    if library is not None:
        library_summary = build_library_summary(library["payload"], library["captured_at"])

    timetable_payload = None
    if timetable is not None:
        payload = dict(tt_payload)
        payload["capturedAt"] = timetable["captured_at"]
        timetable_payload = build_timetable(
            payload,
            moment,
            store.get_setting("semester_start"),
            store.get_setting("period_profile") or DEFAULT_PERIOD_PROFILE,
        )

    return {
        "courses": courses,
        "assignments": assignments,
        "library": library_summary,
        "timetable": timetable_payload,
    }


@router.get("/bootstrap", dependencies=[Depends(guard.require_device)])
async def bootstrap(request: Request) -> dict:
    app = _state(request)
    moment = now()
    body = app.collector.status_info()
    # 演示模式：首次打开时同步补齐演示数据，避免首屏空着等后台采集
    # （演示适配器是本地构造，不含任何外部请求，不会拖慢首屏）
    if app.config.demo and any(item["state"] == "never" for item in body["sources"]):
        await app.collector.run(force=True)
        body = app.collector.status_info()
    body["serverTime"] = iso(moment)
    authed = body["session"]["state"] != "none"
    # 上次结果就是「需登录」的源，进页面即自动重登一次（ISS-DS-124）：
    # 前端不该要求用户先点一次刷新才知道要重登。冷却与并发保护在 AutoRenewer 里。
    if authed and app.collector.renew_expired():
        body = app.collector.status_info()
        body["serverTime"] = iso(moment)
    body.update(_aggregate(app, moment))
    if authed:
        await app.collector.refresh_if_stale()
    return body


@router.get("/seats/floors/{floor_id}", dependencies=[Depends(guard.require_device)])
async def floor_seats(floor_id: str, request: Request) -> dict:
    app = _state(request)
    snapshot = app.store.snapshot("library")
    if snapshot is None:
        raise errors.not_found("暂无座位数据")
    detail = build_floor_seats(snapshot["payload"], floor_id, snapshot["captured_at"])
    if detail is None:
        raise errors.not_found("楼层不存在")
    return detail


@router.post("/sync", status_code=202, dependencies=[Depends(guard.require_device)])
async def sync(request: Request) -> JSONResponse:
    app = _state(request)
    body = await request.json() if await request.body() else {}
    sources = body.get("sources") if isinstance(body, dict) else None
    if sources is not None and not isinstance(sources, list):
        raise errors.validation("sources 必须是数组")
    result = await app.collector.run(sources, force=True)
    return JSONResponse(status_code=202, content=result)
