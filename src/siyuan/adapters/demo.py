"""演示数据适配器（FR-S10，REQ-010，V1.1）。

只由 `--demo` 启动时注册，真实模式不引入本模块的任何实例（总体设计 §5.2 / KD-06）：
- 三个适配器都直接返回构造好的载荷，**不发任何网络请求**，也不需要会话；
- 数据日期相对「当前时刻」生成，演示任何时候打开都是本周 / 未到期；
- 载荷结构与真实适配器一致，下游 domain 与前端不需要区分模式。

真实模式是否混入演示数据由注册表决定（`main.build_adapters`），不靠运行时开关。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from ..domain.clock import now

# 演示课程：课表课程号 KCH 与学堂课程一一对应，跨源联动可直接演示（REQ-025）
COURSES: tuple[dict, ...] = (
    {"kch": "CST4501", "name": "自然语言处理", "teacher": "李伟", "lmsId": "demo-1"},
    {"kch": "AI3002", "name": "机器学习", "teacher": "王芳", "lmsId": "demo-2"},
    {"kch": "MATH2101", "name": "概率论与数理统计", "teacher": "张敏", "lmsId": "demo-3"},
    {"kch": "CS3301", "name": "数据库系统", "teacher": "刘洋", "lmsId": "demo-4"},
    {"kch": "ENG1001", "name": "学术英语", "teacher": "陈静", "lmsId": "demo-5"},
    {"kch": "PE1001", "name": "体育", "teacher": "赵磊", "lmsId": "demo-6"},
)

# 课表槽位：day 1=周一，weeks 为教学周列表
SLOTS: tuple[dict, ...] = (
    {"kch": "CST4501", "day": 1, "periodStart": 1, "periodEnd": 2, "room": "主楼 B203", "weeks": list(range(1, 17))},
    {"kch": "AI3002", "day": 1, "periodStart": 3, "periodEnd": 4, "room": "主楼 A101", "weeks": list(range(1, 9))},
    {"kch": "MATH2101", "day": 2, "periodStart": 1, "periodEnd": 2, "room": "中二 1201", "weeks": list(range(1, 17))},
    {"kch": "CS3301", "day": 2, "periodStart": 5, "periodEnd": 6, "room": "主楼 C305", "weeks": list(range(1, 17))},
    {"kch": "ENG1001", "day": 3, "periodStart": 3, "periodEnd": 4, "room": "外文楼 208", "weeks": list(range(1, 17))},
    {"kch": "AI3002", "day": 3, "periodStart": 7, "periodEnd": 8, "room": "主楼 A101", "weeks": list(range(9, 17))},
    {"kch": "PE1001", "day": 4, "periodStart": 5, "periodEnd": 6, "room": "田径场", "weeks": list(range(1, 17))},
    {"kch": "CST4501", "day": 4, "periodStart": 9, "periodEnd": 10, "room": "主楼 B203", "weeks": list(range(1, 17))},
    {"kch": "MATH2101", "day": 5, "periodStart": 3, "periodEnd": 4, "room": "中二 1201", "weeks": list(range(1, 17))},
)

# 待办：offset 为相对当前时刻的小时数，正数未到期、负数已逾期
TODOS: tuple[dict, ...] = (
    {"id": "d1", "kch": "CST4501", "title": "第三次编程作业", "type": "作业", "status": "unsubmitted", "offset": 30},
    {"id": "d2", "kch": "CST4501", "title": "期末项目选题报告", "type": "作业", "status": "submitted", "offset": 120},
    {"id": "d3", "kch": "AI3002", "title": "第四章课后习题", "type": "作业", "status": "unsubmitted", "offset": 96},
    {"id": "d4", "kch": "AI3002", "title": "实验二 回归建模", "type": "作业", "status": "graded", "offset": -240, "score": 92},
    {"id": "d5", "kch": "MATH2101", "title": "期中测验", "type": "测验", "status": "unsubmitted", "offset": -48},
    {"id": "d6", "kch": "CS3301", "title": "数据库设计作业", "type": "作业", "status": "submitted", "offset": 8},
    {"id": "d7", "kch": "ENG1001", "title": "学术写作练习", "type": "作业", "status": "unsubmitted", "offset": 168},
)

# 座位：楼层 → 区域 → 座位数（与真实四层规模同量级）
FLOORS: tuple[dict, ...] = (
    {
        "id": "2",
        "name": "二层",
        "areas": (
            ("A", "中文现刊阅览区", 96, 0.62),
            ("B", "中文图书借阅区", 120, 0.48),
            ("C", "电子阅览区", 64, 0.75),
        ),
    },
    {
        "id": "3",
        "name": "三层",
        "areas": (
            ("D", "外文图书阅览区", 88, 0.41),
            ("E", "研究生自习区", 132, 0.86),
            ("F", "研讨间", 32, 0.25),
            ("G", "过刊阅览区", 56, 0.70),
        ),
    },
    {
        "id": "4",
        "name": "四层",
        "areas": (
            ("H", "自习区", 150, 0.55),
            ("I", "培训教室", 48, 0.10),
            ("J", "工具书阅览区", 40, 0.38),
        ),
    },
    {
        "id": "5",
        "name": "五层",
        "areas": (
            ("K", "特藏阅览区", 36, 0.30),
            ("L", "小组讨论区", 44, 0.52),
            ("M", "数字资源体验区", 28, 0.18),
        ),
    },
)


# 全课程完成度合成样本（REQ-015）：只用于演示 available / unknown 两态的界面表现。
# `complete: true` 表示这份计数是「该课全部作业」的完整样本；`complete: false` 用于演示
# 无法证明完整时的降级（前端不显示任何已交/总数）。**不作为 REQ-015 真实来源证据。**
COMPLETION: tuple[dict, ...] = (
    {
        "courseId": "demo-1",
        "complete": True,
        "items": (
            {"id": "c1", "status": "submitted"},
            {"id": "c2", "status": "graded"},
            {"id": "c3", "status": "unsubmitted"},
            {"id": "c4", "status": "unsubmitted"},
        ),
    },
    {"courseId": "demo-2", "complete": False, "submitted": 0, "total": 3},
)


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def _semester(moment: datetime) -> dict:
    """当前教学周固定为第 7 周，开学日为本周一往前 6 周。"""
    monday = moment.date() - timedelta(days=moment.weekday())
    start = monday - timedelta(weeks=6)
    year = start.year if start.month >= 8 else start.year - 1
    return {
        "code": f"{year}-{year + 1}-1",
        "startDate": start.isoformat(),
        "totalWeeks": 16,
    }


class DemoLmsAdapter:
    source = "lms"

    async def fetch(self, session: dict) -> object:  # noqa: ARG002 - 演示不读会话
        from .base import SourceResult

        moment = now()
        semester = _semester(moment)
        courses = [
            {
                "id": course["lmsId"],
                "name": course["name"],
                "teachers": [course["teacher"]],
                "code": course["kch"],
            }
            for course in COURSES
        ]
        by_kch = {course["kch"]: course for course in COURSES}
        todos = []
        for todo in TODOS:
            course = by_kch[todo["kch"]]
            due = moment + timedelta(hours=todo["offset"])
            todos.append(
                {
                    "id": todo["id"],
                    "courseId": course["lmsId"],
                    "courseName": course["name"],
                    "title": todo["title"],
                    "type": todo["type"],
                    "due": _iso(due),
                    "status": todo["status"],
                    "score": todo.get("score"),
                    "url": f"https://lms.xjtu.edu.cn/course/{course['lmsId']}/homework/{todo['id']}",
                }
            )
        return SourceResult.ok(
            {
                "courses": courses,
                "todos": todos,
                "semester": semester,
                # 合成样本：演示角标已标明「演示数据」，不进真实模式。
                # 不写 capturedAt —— 由本次快照的采集时间统一填充，避免跨批次误判为 unknown
                "courseCompletion": [dict(row) for row in COMPLETION],
            }
        )


class DemoTimetableAdapter:
    source = "timetable"

    async def fetch(self, session: dict) -> object:  # noqa: ARG002
        from .base import SourceResult

        moment = now()
        courses = [
            {"kch": course["kch"], "name": course["name"], "teacher": course["teacher"]}
            for course in COURSES
        ]
        slots = []
        for slot in SLOTS:
            course = next(item for item in COURSES if item["kch"] == slot["kch"])
            slots.append(
                {
                    "kch": slot["kch"],
                    "day": slot["day"],
                    "periodStart": slot["periodStart"],
                    "periodEnd": slot["periodEnd"],
                    "room": slot["room"],
                    "teacher": course["teacher"],
                    "weeks": slot["weeks"],
                    "weeksText": _weeks_text(slot["weeks"]),
                }
            )
        return SourceResult.ok({"semester": _semester(moment), "courses": courses, "slots": slots})


class DemoLibraryAdapter:
    source = "library"

    async def fetch(self, session: dict) -> object:  # noqa: ARG002
        from .base import SourceResult

        floors = []
        for floor in FLOORS:
            areas = []
            for index, (area_id, name, total, rate) in enumerate(floor["areas"]):
                seats = []
                for number in range(1, total + 1):
                    # 已占比例按固定步长铺开，保证每次打开分布一致
                    occupied = (number * 7 + index) % 10 >= 10 - int(round(rate * 10))
                    seats.append(
                        {
                            "number": f"{area_id}{number:03d}",
                            "status": "occupied" if occupied else "available",
                        }
                    )
                areas.append(
                    {
                        "id": f"{floor['id']}{area_id}",
                        "name": name,
                        "state": "read",
                        "seats": seats,
                    }
                )
            floors.append({"id": floor["id"], "name": floor["name"], "areas": areas})
        return SourceResult.ok({"name": "图书馆（演示）", "floors": floors})


def _weeks_text(weeks: list[int]) -> str:
    """把周次列表压成「1-16」这样的区间文字，与真实适配器输出一致。"""
    if not weeks:
        return ""
    parts = []
    start = prev = weeks[0]
    for week in weeks[1:]:
        if week == prev + 1:
            prev = week
            continue
        parts.append(f"{start}-{prev}" if prev > start else str(start))
        start = prev = week
    parts.append(f"{start}-{prev}" if prev > start else str(start))
    return ",".join(parts)


def demo_adapters() -> dict:
    return {
        "lms": DemoLmsAdapter(),
        "library": DemoLibraryAdapter(),
        "timetable": DemoTimetableAdapter(),
    }
