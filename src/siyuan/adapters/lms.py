"""思源学堂适配器（FR-S3，REQ-011/012）。

字段映射由 2026-11-01 本人账号实测确认（ISS-DS-108）：
- `GET /api/todos` → `{"todo_list": [{id, title, course_id, course_name, end_time, type, ...}]}`，
  `end_time` 为 UTC（`2026-11-10T15:59:00Z`），由 domain 统一换成 +08:00；
  该接口语义是「待办」，响应不含提交状态，因此缺省按 `unsubmitted` 处理（BR-01：不按截止时间倒推）。
  **该响应本身没有作业详情地址字段**（ISS-DS-116）：条目随附的地址字段一律不采信
  （`VERIFIED_DETAIL_FIELDS` 为空集），详情地址改由已证页面路由推导，见
  `assignment_detail_url()`。
- `POST /api/my-courses` → `{"courses": [{id, name, instructors:[{name}], semester:{code}, ...}]}`，
  返回跨学期全部课程，必须按当前学期过滤（实测 56 条中仅 7 条为当前学期）。
  每门课的 `url` 是课程首页，只作 `courseUrl`，不当作作业详情。
- `GET /api/current-semester-info` → 当前学期 `code`（`2026-1`）与 `start_date`（`2026-09-14`）。
- 课程完成度（REQ-015，2026-11-03 接入，路线 A）：每门课
  `GET /api/course/<id>/homework-scores`（作业清单 `homework_activities`）+
  `GET /api/course/<id>/homework-student-status`（作业→学生→状态矩阵）；
  矩阵取「我那一列」需要本人 ID，来自 `GET /api/course/<id>/activity-reads-for-user`
  的 `activity_reads[].created_for_id`（与页面自己请求路径里的 ID 相等，已核对）。
  `/api/todos` **不能**当分子或分母：它只含当前待办，过期未提交的作业会掉出去。

结构变化或必需字段缺失 → `failed`，不猜测（总体设计 §3.3）。
"""

from __future__ import annotations

import asyncio
import re
import time
from urllib.parse import urlsplit

from .. import config
from .base import ReadOnlyClient, SourceResult, classify

BASE = "https://lms.xjtu.edu.cn"
TODO_LIST_KEYS = ("todo_list", "todoList", "todos", "activitieList", "activityList")
LMS_HOST = "lms.xjtu.edu.cn"
DIGITS = re.compile(r"^\d+$")

# 完成度采集的有界并发与时间预算：学堂源整体超时 20 秒（config.SOURCE_TIMEOUT），
# 串行 13 门课实测 29.9 秒会把整个数据源拖成超时。
COMPLETION_CONCURRENCY = 10
COMPLETION_BUDGET_SECONDS = 12.0
# 返回窗口：适配器必须在上层的源超时**之前**把已经取到的数据交回去，这段时间
# 留给归一化/写快照，不用于网络请求。预算按源剩余时间算（min(固定预算, 剩余)），
# 不是「基础采集耗时 + 12 秒」——后者必然越过源超时，把待办一起丢掉（ISS-P-011）。
SOURCE_RETURN_RESERVE_SECONDS = 1.5


def return_reserve(source_timeout: float) -> float:
    """按时长缩放返回窗口：20 秒源留 1.5 秒，缩时测试的 0.2 秒源留 0.02 秒。"""
    return min(SOURCE_RETURN_RESERVE_SECONDS, max(0.0, source_timeout) * 0.1)

# 作业详情地址的「已核实字段」登记表：只有随条目**自身**下发、且归属经契约核对的字段
# 才有资格成为 Assignment.url。2026-11-01/11-02 实测 /api/todos 无任何 url 字段
# （ISS-DS-108/116），所以这里保持空集。真实地址改由固定页面路由推导，见
# `assignment_detail_url()`：该模板在 2026-11-03 的页面观察中两次命中（待办 id 就是
# 活动 id、course_id 就是所属课程），属**已证模板**，不再是猜测拼接。
VERIFIED_DETAIL_FIELDS: tuple[str, ...] = ()

# 作业详情页面路由（已证模板，数字段严格校验）：/course/<course_id>/learning-activity#/<activity_id>
DETAIL_ROUTE = "https://" + LMS_HOST + "/course/{course_id}/learning-activity#/{activity_id}"

# 提交状态矩阵的枚举 → 统一状态。只登记实测并锚定过的取值，其他枚举一律 unknown，
# 不默认算已交或未交。锚定方法同上：枚举 × `user_submit_count` × `marked_submitted`。
SUBMIT_STATUS_ENUM = {
    "un_submitted": "unsubmitted",  # 未提交（user_submit_count=0，无 marked_submitted 记录）
    "un_marked": "submitted",  # 已提交未批阅（user_submit_count=1，marked_submitted=1）
    "scored": "graded",  # 已提交已评分（4/4 条 user_submit_count=1、marked_submitted=1，见枚举取证日志）
}


def assignment_detail_url(course_id: object, activity_id: object) -> str | None:
    """按已证页面路由拼作业详情地址；任一段不是数字就返回 None（不猜）。"""
    if course_id is None or activity_id is None:
        return None
    if not (DIGITS.match(str(course_id)) and DIGITS.match(str(activity_id))):
        return None
    return DETAIL_ROUTE.format(course_id=course_id, activity_id=activity_id)



def trusted_detail_url(raw: object) -> str | None:
    """作业详情地址的最低可信条件：https + 学堂主机 + 不含凭据。

    域名通过只是必要条件，不构成归属证据；归属由 `VERIFIED_DETAIL_FIELDS` 决定。
    """
    if not isinstance(raw, str) or not raw.strip():
        return None
    candidate = raw.strip()
    try:
        parsed = urlsplit(candidate)
    except ValueError:
        return None
    if parsed.scheme != "https":
        return None
    if parsed.hostname != LMS_HOST:
        return None
    if parsed.username or parsed.password:
        return None
    return candidate


STATUS_MAP = {
    "unsubmitted": "unsubmitted",
    "submitted": "submitted",
    "graded": "graded",
    "未提交": "unsubmitted",
    "待提交": "unsubmitted",
    "已提交": "submitted",
    "已批阅": "graded",
    "1": "unsubmitted",
    "2": "submitted",
    "3": "graded",
}

TYPE_MAP = {
    "homework": "作业",
    "assignment": "作业",
    "quiz": "测验",
    "test": "测验",
    "exam": "考试",
    "discussion": "讨论",
    "activity": "活动",
}


def _first(mapping: dict, keys: tuple[str, ...]):
    for key in keys:
        if key in mapping and mapping[key] not in (None, ""):
            return mapping[key]
    return None


def _find_rows(payload) -> list[dict] | None:
    """在学堂响应中定位待办数组（结构可能有 envelope）。"""
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if not isinstance(payload, dict):
        return None
    for key in TODO_LIST_KEYS:
        if isinstance(payload.get(key), list):
            return [row for row in payload[key] if isinstance(row, dict)]
    for value in payload.values():
        found = _find_rows(value)
        if found:
            return found
    return None


def _find_course_rows(payload) -> list[dict]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("courses", "courseList", "list", "rows", "data", "result"):
            if isinstance(payload.get(key), (list, dict)):
                found = _find_course_rows(payload[key])
                if found:
                    return found
    return []


def _teacher_names(raw) -> list[str]:
    if isinstance(raw, str):
        return [part for part in (raw.strip(),) if part]
    if isinstance(raw, list):
        names = []
        for item in raw:
            name = item.get("name") if isinstance(item, dict) else item
            if isinstance(name, str) and name.strip():
                names.append(name.strip())
        return names
    return []


def class_type(raw) -> str:
    text = str(raw).strip()
    return TYPE_MAP.get(text.lower(), text or "作业")


def normalize_courses(payload, semester_code: str | None = None) -> list[dict]:
    courses = []
    for row in _find_course_rows(payload):
        course_id = _first(row, ("id", "courseId", "siteId"))
        name = _first(row, ("name", "title", "courseName"))
        if course_id is None or not name:
            continue
        semester = row.get("semester")
        code = semester.get("code") if isinstance(semester, dict) else None
        if semester_code and code and str(code) != semester_code:
            continue
        courses.append(
            {
                "id": str(course_id),
                "name": str(name),
                "teachers": _teacher_names(
                    _first(row, ("instructors", "teachers", "teacherNames", "teacher"))
                ),
                "code": _first(row, ("course_code", "courseCode")),
                # 2026-11-01 实测：my-courses 每门课自带 `url`（/course/<id>/index），
                # 这是**课程首页**，只作 courseUrl 展示，不冒充作业详情（V11 修正）
                "url": _first(row, ("url", "courseUrl")),
            }
        )
    return courses


def normalize_todos(
    payload, detail_fields: tuple[str, ...] = VERIFIED_DETAIL_FIELDS
) -> tuple[list[dict], str | None]:
    rows = _find_rows(payload)
    if rows is None:
        return [], "待办列表结构无法识别"
    todos = []
    for row in rows:
        todo_id = _first(row, ("id", "todoId", "activityId", "homeworkId"))
        title = _first(row, ("title", "name", "activityTitle", "homeworkTitle"))
        if todo_id is None or not title:
            return [], "待办字段缺失"
        course_id = _first(row, ("course_id", "courseId", "siteId"))
        raw_status = _first(row, ("status", "submitStatus", "state", "submitState"))
        if raw_status is None:
            # /api/todos 本身即「待办」列表，无状态字段时按未提交处理
            status = "unsubmitted"
        else:
            status = STATUS_MAP.get(str(raw_status).strip().lower(), "unknown")
        detail_url = None
        for field in detail_fields:
            detail_url = trusted_detail_url(row.get(field))
            if detail_url is not None:
                break
        if detail_url is None:
            # 条目自身没有地址字段，改用已证页面路由（数字段严格校验）
            detail_url = assignment_detail_url(course_id, todo_id)
        todos.append(
            {
                "id": str(todo_id),
                "courseId": str(course_id) if course_id is not None else None,
                "courseName": _first(row, ("course_name", "courseName")),
                "title": str(title),
                "type": class_type(_first(row, ("type", "activityType", "category"))),
                "due": _first(row, ("end_time", "due", "deadline", "endTime", "dueTime")),
                "status": status,
                "score": _first(row, ("score", "grade", "mark")),
                "url": detail_url,
            }
        )
    return todos, None


def parse_semester(payload) -> dict:
    """current-semester-info → {code, startDate}；结构不符时返回空字典。"""
    semester = payload.get("semester") if isinstance(payload, dict) else None
    if not isinstance(semester, dict):
        return {}
    code = semester.get("code")
    start = semester.get("start_date") or semester.get("startDate")
    result = {}
    if isinstance(code, str) and code.strip():
        result["code"] = code.strip()
    if isinstance(start, str) and start.strip():
        result["startDate"] = start.strip()[:10]
    return result


# ------------------------------------------------------------------ 完成度（REQ-015）
def identity_from_reads(payload) -> str | None:
    """从 `activity-reads-for-user` 的响应里取出本人 ID。

    该接口的语义是「本会话用户在某课程的已读记录」，所以记录上的 `created_for_id`
    就是本人 ID。只有在**取值唯一**时才认：出现多个不同取值说明这个假设不成立，
    宁可返回 None 让上层降级，也不挑一个当自己（ISS-DS-115 口径：不猜）。
    """
    rows = payload.get("activity_reads") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return None
    ids = {
        str(row.get("created_for_id"))
        for row in rows
        if isinstance(row, dict) and row.get("created_for_id") is not None
    }
    if len(ids) != 1:
        return None
    value = ids.pop()
    return value if DIGITS.match(value) else None


def homework_activity_ids(payload) -> list[str] | None:
    """`homework-scores.homework_activities[]` 的 ID 序列。

    缺 id、id 非数字或出现重复 → 返回 None（这一门课的计数不可证，不用长度凑数）。
    """
    rows = payload.get("homework_activities") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return None
    ids: list[str] = []
    for row in rows:
        raw = row.get("id") if isinstance(row, dict) else None
        if raw is None or not DIGITS.match(str(raw)):
            return None
        ids.append(str(raw))
    if len(set(ids)) != len(ids):
        return None
    return ids


def completion_row(course_id: str, activity_ids: list[str], status_payload, self_id: str) -> dict:
    """把「作业清单 + 状态矩阵」折成一行 courseCompletion。

    available（`complete=True`）的必要条件，缺一条即 unknown：
    1. 矩阵的作业键集合与 `homework_activities` 的 ID 集合**完全相同**（多一条少一条都
       说明两个来源覆盖不一致，不拿其中一个凑数；实测有一门课矩阵 4 条而清单 2 条，
       多出的两条 `activities` 里查不到，因此该课保持 unknown）；
    2. 每条作业都有本人那一格；
    3. 每条状态都在实测枚举内（未观测取值一律 unknown）。
    `total = 0`（两个来源都为空且一致）可以 available，由前端显示 0/0，不以未知代替。
    """
    row = {"courseId": course_id, "complete": False, "submitted": None, "total": None}
    if not isinstance(status_payload, dict) or not self_id:
        return row
    if set(status_payload.keys()) != set(activity_ids):
        return row
    submitted = 0
    for activity_id in activity_ids:
        students = status_payload.get(activity_id)
        if not isinstance(students, dict) or self_id not in students:
            return row
        status = SUBMIT_STATUS_ENUM.get(str(students[self_id]).strip().lower())
        if status is None:
            return row
        if status in ("submitted", "graded"):
            submitted += 1
    row.update({"complete": True, "submitted": submitted, "total": len(activity_ids)})
    return row


def course_assignments(course_id: str, scores_payload, status_payload, self_id: str) -> list[dict]:
    """Keep actual homework details and only the authenticated student's state.

    Completion totals still require exact coverage. Individual rows are safe to
    display when their own ID, title and student cell exist, even if another
    homework's coverage is incomplete. Never retain the other students' matrix.
    """
    if homework_activity_ids(scores_payload) is None or not isinstance(status_payload, dict) or not self_id:
        return []
    result = []
    for activity in scores_payload["homework_activities"]:
        activity_id = str(activity["id"])
        title = activity.get("title")
        students = status_payload.get(activity_id)
        if not isinstance(title, str) or not title.strip() or activity.get("published") is False:
            continue
        if not isinstance(students, dict) or self_id not in students:
            continue
        result.append({
            "id": activity_id,
            "courseId": course_id,
            "title": title.strip(),
            "type": "作业",
            "due": activity.get("end_time"),
            "status": SUBMIT_STATUS_ENUM.get(str(students[self_id]).strip().lower(), "unknown"),
            "score": None,
            "url": assignment_detail_url(course_id, activity_id),
        })
    return result


def merge_assignments(todos: list[dict], homework: list[dict]) -> list[dict]:
    """Merge by course/activity; verified submission state supersedes todo state."""
    merged = {(str(row.get("courseId")), str(row["id"])): dict(row) for row in todos}
    for row in homework:
        key = (str(row.get("courseId")), str(row["id"]))
        previous = merged.get(key, {})
        combined = {**previous, **{key: value for key, value in row.items() if value is not None}}
        if row.get("status") == "unknown" and previous.get("status"):
            combined["status"] = previous["status"]
        merged[key] = combined
    return list(merged.values())


class _Expired:
    """预算到期的哨兵值：区分「没等到」与「等到了空结果」。"""

    __slots__ = ()


EXPIRED = _Expired()


def _discard(candidate) -> None:
    """没被 await 的协程要显式关闭，否则解释器报 "never awaited"。"""
    close = getattr(candidate, "close", None)
    if close is not None:
        close()


async def _within(awaitable, deadline: float):
    """在共同截止时间内等待；到期取消内部请求并返回 EXPIRED。"""
    left = deadline - time.monotonic()
    if left <= 0:
        _discard(awaitable)
        return EXPIRED
    try:
        return await asyncio.wait_for(awaitable, timeout=left)
    except (asyncio.TimeoutError, TimeoutError):
        return EXPIRED


async def fetch_course_completion(
    client: ReadOnlyClient,
    course_ids: list[str],
    budget: float = COMPLETION_BUDGET_SECONDS,
    *,
    deadline: float | None = None,
) -> list[dict]:
    """逐课取「已交 / 总数」；任何一步不到位就让那门课保持 unknown。

    请求模型（每门课 2 个，身份只在会话内解析一次且最多试 3 门课）：
    GET /api/course/<id>/homework-scores、GET /api/course/<id>/homework-student-status。
    失败不抛出：缺课、缺页、枚举未知都只是「这门课不可证」，不影响其它课程与整个数据源。

    时间预算（ISS-P-011）：`deadline` 是一个**共同单调时钟**截止时间，身份请求、
    课程请求、重试退避、信号量排队和在途任务全部受它约束——
    1. 每次请求都带 `deadline` 交给只读客户端，退避不再无条件睡满；
    2. 拿到信号量之后重查剩余时间，到期就不发新请求（不产生「截止后启动」）；
    3. 到期取消在途任务并 `await` 回收，已完成的课程结果保留，未完成保持 unknown；
    4. 外部取消（清除/关机）原样向上传播，不吞成「这门课没数据」。

    只用**一个**截止时间，不再「每门课各自 12 秒」；适配器按源剩余时间传入。
    """
    targets = [str(cid) for cid in course_ids if DIGITS.match(str(cid))]
    if not targets:
        return []
    if deadline is None:
        deadline = time.monotonic() + budget
    if deadline - time.monotonic() <= 0:
        return []

    self_id: str | None = None
    for course_id in targets[:3]:
        if deadline - time.monotonic() <= 0:
            break
        try:
            response = await _within(
                client.get(
                    f"{BASE}/api/course/{course_id}/activity-reads-for-user", deadline=deadline
                ),
                deadline,
            )
        except Exception:
            continue
        if response is EXPIRED:
            break
        if classify(response) is not None:
            continue
        try:
            self_id = identity_from_reads(response.json())
        except ValueError:
            self_id = None
        if self_id:
            break
    if not self_id:
        # 没有可证的本人 ID → 路线 A 无法取「我那一列」，整块保持未知（不猜）
        return []

    semaphore = asyncio.Semaphore(COMPLETION_CONCURRENCY)

    async def one(course_id: str) -> dict | None:
        try:
            async with semaphore:
                # 排队本身也吃预算：拿到名额时预算已过就不再发请求
                if deadline - time.monotonic() <= 0:
                    return None
                scores = await _within(
                    client.get(f"{BASE}/api/course/{course_id}/homework-scores", deadline=deadline),
                    deadline,
                )
                if scores is EXPIRED or classify(scores) is not None:
                    return None
                activity_ids = homework_activity_ids(scores.json())
                if activity_ids is None:
                    return None
                # 两个请求之间同样复查：不在截止后启动新请求
                if deadline - time.monotonic() <= 0:
                    return None
                statuses = await _within(
                    client.get(
                        f"{BASE}/api/course/{course_id}/homework-student-status", deadline=deadline
                    ),
                    deadline,
                )
                if statuses is EXPIRED or classify(statuses) is not None:
                    return None
                status_payload = statuses.json()
                row = completion_row(course_id, activity_ids, status_payload, self_id)
                items = course_assignments(course_id, scores.json(), status_payload, self_id)
                if items:
                    row["assignments"] = items
                return row
        except asyncio.CancelledError:
            raise  # 外部取消正常传播（清除/关机不得被当成「没数据」）
        except Exception:
            return None

    tasks = {course_id: asyncio.create_task(one(course_id)) for course_id in targets}
    done: set[asyncio.Task] = set()
    try:
        done, still_running = await asyncio.wait(
            list(tasks.values()), timeout=max(0.0, deadline - time.monotonic())
        )
        for task in still_running:
            task.cancel()
        if still_running:
            # 取消后必须 await 回收，否则会留下「已取消但未结束」的任务
            await asyncio.gather(*still_running, return_exceptions=True)
    except asyncio.CancelledError:
        for task in tasks.values():
            task.cancel()
        await asyncio.gather(*tasks.values(), return_exceptions=True)
        raise

    rows: list[dict] = []
    for course_id in targets:  # 按课程原序输出，避免 set 顺序影响快照
        task = tasks[course_id]
        if task not in done:
            continue
        try:
            row = task.result()
        except BaseException:
            row = None
        if row is not None:
            rows.append(row)
    return rows


class LmsAdapter:
    source = "lms"

    def __init__(self, transport=None, timeout: float | None = None):
        self._transport = transport
        # 源超时由 Collector 决定（config.SOURCE_TIMEOUT）；这里显式接收是为了让适配器
        # 自己能算出「还剩多少时间可以花在完成度上」，缩时测试也能给同一个口径。
        self._timeout = timeout

    def source_timeout(self) -> float:
        if self._timeout is not None:
            return self._timeout
        return config.SOURCE_TIMEOUT.get("lms", 20.0)

    async def fetch(self, session: dict) -> SourceResult:
        started = time.monotonic()
        source_timeout = self.source_timeout()
        # 共同截止时间：所有网络请求（含重试）必须在「源超时 - 返回窗口」前结束，
        # 否则 Collector 的 wait_for 会把整次采集取消，连已经取到的待办一起丢掉。
        request_deadline = started + source_timeout - return_reserve(source_timeout)
        client = ReadOnlyClient(cookies=session.get("cookies") or {}, transport=self._transport)
        try:
            todos_response = await client.get(f"{BASE}/api/todos", deadline=request_deadline)
        except Exception as exc:  # 网络类异常统一降级
            return SourceResult.failed(f"学堂请求失败：{type(exc).__name__}")
        stopped = classify(todos_response)
        if stopped is not None:
            return stopped
        todos, error = normalize_todos(todos_response.json())
        if error is not None:
            return SourceResult.failed(f"学堂{error}")

        semester: dict = {}
        try:
            info_response = await client.get(
                f"{BASE}/api/current-semester-info", deadline=request_deadline
            )
            if info_response.status_code < 400:
                semester = parse_semester(info_response.json())
        except Exception:
            semester = {}

        courses: list[dict] = []
        courses_error: str | None = None
        try:
            courses_response = await client.post(
                f"{BASE}/api/my-courses",
                json_body={"page": 0, "size": 200},
                deadline=request_deadline,
            )
        except Exception:
            courses_response = None
        if courses_response is not None:
            stopped = classify(courses_response)
            if stopped is None:
                courses = normalize_courses(courses_response.json(), semester.get("code"))
            elif stopped.status == "needs_login":
                return stopped
            else:
                courses_error = stopped.error

        payload = {"courses": courses, "todos": todos, "semester": semester}
        # 全课程完成度（REQ-015）：只在能证明「覆盖完整 + 状态已知」时给 available 行，
        # 其余保持 unknown；取不到就留空列表，绝不退化成 my-courses 的百分比。
        # 预算 = min(固定上限, 源剩余时间)：基础采集花掉的时间直接从预算里扣，
        # 不是在上面再追加 12 秒（ISS-P-011）。课程级请求走共用连接（每请求新建
        # 客户端时握手开销远大于响应本身）。
        if courses:
            completion_deadline = min(
                time.monotonic() + COMPLETION_BUDGET_SECONDS, request_deadline
            )
            if completion_deadline - time.monotonic() > 0:
                async with ReadOnlyClient(
                    cookies=session.get("cookies") or {}, transport=self._transport
                ) as pooled:
                    payload["courseCompletion"] = await fetch_course_completion(
                        pooled,
                        [str(course["id"]) for course in courses],
                        deadline=completion_deadline,
                    )
        # Preserve /todos as the original pending feed, but publish the merged
        # list for the UI, including submitted and graded course homework.
        homework = []
        for row in payload.get("courseCompletion", []):
            homework.extend(row.pop("assignments", []))
        payload["assignments"] = merge_assignments(todos, homework)
        if courses_error:
            return SourceResult.partial(payload, f"课程列表未取到：{courses_error}")
        if semester.get("code") and not courses:
            return SourceResult.partial(payload, "本学期课程列表为空")
        return SourceResult.ok(payload)
