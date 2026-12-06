"""纯函数领域规则：作业统计与排序（接口设计 §4.4，REQ-011～014）。

判定规则集中在这里，前端只做展示格式化（KD-02）。
"""

from __future__ import annotations

import math
from datetime import datetime

from .clock import parse_iso

VALID_STATUS = {"unsubmitted", "submitted", "graded", "unknown"}

DAY = 86400
URGENT_WINDOW = 48 * 3600


def normalize_status(raw: object) -> str:
    """学堂原始状态 → 统一状态（BR-01：不按截止时间倒推）。"""
    if not isinstance(raw, str):
        return "unknown"
    value = raw.strip().lower()
    if value in VALID_STATUS:
        return value
    mapping = {
        "未提交": "unsubmitted",
        "待提交": "unsubmitted",
        "未完成": "unsubmitted",
        "已提交": "submitted",
        "已批阅": "graded",
        "已评分": "graded",
        "已阅": "graded",
    }
    return mapping.get(value, "unknown")


def due_in_seconds(due: datetime, now: datetime) -> int:
    """`due - now` 的整秒差，口径见 规则决策记录 RD-01。

    正数向上取、负数向下取，保证「未逾期即 ≥ 1 秒、逾期即 ≤ 0 秒」不因截断
    产生「pending 但剩余 0 秒」的自相矛盾（`due = now + 0.4s` 曾落到 0）。
    """
    delta = (due - now).total_seconds()
    return int(math.ceil(delta)) if delta > 0 else int(math.floor(delta))


def derive_state(status: str, due: datetime | None, now: datetime) -> str:
    """接口设计 §4.4 推导规则表，零秒边界按 规则决策记录 RD-01 收敛。

    `due > now` 才是 pending；`due <= now`（含零秒）一律 overdue，
    与前端 `format.js::isOverdue(s) = s <= 0` 及 REQ-013「不出现剩余 0 分钟」一致
    （原 §4.4 表格的 `due >= serverTime` 与同节倒计时契约冲突，已登记 ISS-DS-117）。
    """
    if status == "unknown":
        return "unknown"
    if status == "unsubmitted":
        if due is None:
            return "unknown"
        return "pending" if due > now else "overdue"
    if status == "submitted":
        return "submitted"
    if status == "graded":
        return "graded"
    return "unknown"


def build_assignments(
    raw_todos: list[dict],
    lms_course_names: dict[str, str],
    course_keys: dict[str, str],
    now: datetime,
    captured_at: str,
    course_urls: dict[str, str] | None = None,
    course_completion: list[dict] | None = None,
) -> dict:
    """清单 + 统计 + 可选的全课程完成度（V11 修正）。

    两类地址严格分离（接口未知值用 null）：
    - `url`：**只**来自条目自身经核实的详情地址（适配器已按字段登记表核过归属），
      没有就是 `null`，不再回退到课程首页（原回退会让人以为能直达该作业）；
    - `courseUrl`：所属课程首页，仅作课程入口保留，前端不把它渲染成作业详情。
    """
    course_urls = course_urls or {}
    items: list[dict] = []
    for todo in raw_todos:
        todo_id = todo.get("id")
        title = todo.get("title")
        if not todo_id or not title:
            # 结构变化或字段缺失 → 该行丢弃，由适配器把源标为 failed（不猜测）
            continue
        status = normalize_status(todo.get("status"))
        due_raw = todo.get("due")
        due = parse_iso(due_raw) if isinstance(due_raw, str) else None
        state = derive_state(status, due, now)
        remaining = due_in_seconds(due, now) if due is not None else None
        course_id = todo.get("courseId")
        course_key = course_keys.get(course_id) if course_id else None
        score = todo.get("score")
        url = todo.get("url")
        course_url = course_urls.get(str(course_id)) if course_id else None
        items.append(
            {
                "id": f"lms-{todo_id}",
                "courseKey": course_key,
                "courseName": lms_course_names.get(course_id) if course_id else None,
                "title": title,
                "type": todo.get("type") or "作业",
                "due": due.isoformat() if due is not None else None,
                "status": status,
                "state": state,
                "score": score if isinstance(score, (int, float)) else None,
                "dueInSeconds": remaining,
                "urgent": bool(
                    state == "pending"
                    and remaining is not None
                    and 0 < remaining <= URGENT_WINDOW
                ),
                # 未知即 null：不拿课程页地址凑数，也不拼接 ID 路径
                "url": url if isinstance(url, str) and url else None,
                "courseUrl": course_url if isinstance(course_url, str) and course_url else None,
            }
        )
    items.sort(key=_sort_key)
    names_by_key = {
        course_keys[str(course_id)]: name
        for course_id, name in lms_course_names.items()
        if str(course_id) in course_keys and name
    }
    return {
        "capturedAt": captured_at,
        "stats": _stats(items),
        "items": items,
        "courseStats": _course_stats(items),
        # 无全量来源时为空数组；有来源也只放经校验的 available/unknown 项
        "courseCompletion": build_course_completion(course_completion, captured_at, names_by_key),
    }


def _count(value: object) -> int | None:
    """只接受非负整数；bool 与浮点一律视为不可信（不四舍五入）。"""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 0 else None


def _counts_from_items(items: object, course_key: str) -> tuple[int, int] | None:
    """从全量条目计数：ID 去重、同 ID 状态冲突即不可信、任一状态未知即不可信。"""
    if not isinstance(items, list) or not items:
        return None
    seen: dict[str, str] = {}
    for raw in items:
        if not isinstance(raw, dict):
            return None
        raw_id = raw.get("id")
        if raw_id is None or str(raw_id).strip() == "":
            return None
        owner = raw.get("courseKey") or raw.get("courseId")
        if owner is not None and str(owner) != course_key:
            # 条目属于别的课程 → 不能算进这门课
            return None
        status = normalize_status(raw.get("status"))
        if status == "unknown":
            return None
        key = str(raw_id).strip()
        if key in seen and seen[key] != status:
            return None
        seen[key] = status
    total = len(seen)
    submitted = sum(1 for status in seen.values() if status in ("submitted", "graded"))
    return submitted, total


def build_course_completion(
    rows: list[dict] | None,
    captured_at: str,
    course_names: dict[str, str] | None = None,
) -> list[dict]:
    """全课程完成度（REQ-015），`scope = "course"`，只接受可证明完整的计数。

    available 的必要条件（缺一条即 unknown，计数一律 null，不以 0 代替未知）：
    1. 显式声明完整（`complete: true`）；
    2. 属于同一采集批次（`capturedAt` 缺失或与本次 `captured_at` 相同）；
    3. 计数为整数且 `0 <= submitted <= total`，或由全量条目按 ID 去重后计数；
    4. 条目状态齐全、同 ID 无冲突、无跨课程条目；同一课程只能出现一次。
    已批阅计入已交；`total = 0` 可以 available（前端显示 0/0、不算百分比）。
    """
    names = course_names or {}
    buckets: dict[str, dict] = {}
    duplicates: set[str] = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        key = row.get("courseKey")
        if not isinstance(key, str) or not key.strip():
            continue
        key = key.strip()
        if key in buckets:
            # 同一课程出现多次 → 无法判断哪份可信，整门课降为未知
            duplicates.add(key)
            continue
        entry = {
            "courseKey": key,
            "courseName": row.get("courseName") or names.get(key),
            "scope": "course",
            "state": "unknown",
            "submitted": None,
            "total": None,
            "capturedAt": captured_at,
        }
        batch = row.get("capturedAt") or row.get("batch")
        same_batch = batch is None or str(batch) == str(captured_at)
        if row.get("complete") is True and same_batch:
            if "items" in row:
                counts = _counts_from_items(row.get("items"), key)
            else:
                submitted = _count(row.get("submitted"))
                total = _count(row.get("total"))
                counts = (
                    (submitted, total)
                    if submitted is not None and total is not None and submitted <= total
                    else None
                )
            if counts is not None:
                entry["state"] = "available"
                entry["submitted"], entry["total"] = counts
        buckets[key] = entry
    for key in duplicates:
        entry = buckets[key]
        entry["state"] = "unknown"
        entry["submitted"] = entry["total"] = None
    return sorted(buckets.values(), key=lambda item: item["courseKey"])


def _course_stats(items: list[dict]) -> list[dict]:
    """每门课在本清单内的已提交数与条数（REQ-015）。

    口径只覆盖「清单里出现过的条目」（`scope = "todos"`）：学堂 `/api/todos`
    只返回待办、且响应没有总数，因此这里**不推算课程的全部作业数**，
    分母永远等于清单内该课条数，避免编造（ISS-DS-115）。
    """
    buckets: dict[str, dict] = {}
    for item in items:
        key = item["courseKey"]
        if not key:
            continue
        bucket = buckets.setdefault(
            key,
            {
                "courseKey": key,
                "courseName": item.get("courseName"),
                "submitted": 0,
                "pending": 0,
                "overdue": 0,
                "unknown": 0,
                "total": 0,
                "scope": "todos",
            },
        )
        bucket["total"] += 1
        state = item["state"]
        if state in ("submitted", "graded"):
            bucket["submitted"] += 1
        elif state == "pending":
            bucket["pending"] += 1
        elif state == "overdue":
            bucket["overdue"] += 1
        else:
            bucket["unknown"] += 1
    return sorted(buckets.values(), key=lambda row: row["courseKey"])


def _sort_key(item: dict) -> tuple:
    state = item["state"]
    group = {"overdue": 0, "pending": 1, "unknown": 2}.get(state, 3)
    due = item["dueInSeconds"]
    if group in (0, 1, 2):
        # 未提交、已逾期按截止升序；无截止时间的排在组尾
        return (group, due is None, due if due is not None else 0)
    # 已提交、已批阅按截止降序沉底
    return (group, due is None, -(due if due is not None else 0))


def _stats(items: list[dict]) -> dict:
    pending = within_7d = overdue = submitted = unknown = 0
    for item in items:
        state = item["state"]
        if state == "pending":
            pending += 1
            if item["dueInSeconds"] is not None and item["dueInSeconds"] <= 7 * DAY:
                within_7d += 1
        elif state == "overdue":
            overdue += 1
        elif state in ("submitted", "graded"):
            submitted += 1
        else:
            unknown += 1
    return {
        "pending": pending,
        "within7d": within_7d,
        "overdue": overdue,
        "submitted": submitted,
        "unknown": unknown,
    }
