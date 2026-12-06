"""课程跨源对齐（接口设计 §4.3，修复 L4 / ISS-008，REQ-025）。

只做确定性匹配：规范化名称完全相同且唯一，同名时用教师交集消歧；
歧义或缺失一律不匹配，宁可不联动也不错联动。
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

# 去掉尾部括号内的班级 / 教学班标记，例如“（01班）”“(教学1班)”
_CLASS_SUFFIX_RE = re.compile(r"[（(][^（()）]*班[^（()）]*[）)]\s*$")
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_name(name: str) -> str:
    if not isinstance(name, str):
        return ""
    text = unicodedata.normalize("NFKC", name)
    text = _WHITESPACE_RE.sub("", text)
    while True:
        stripped = _CLASS_SUFFIX_RE.sub("", text)
        if stripped == text:
            break
        text = stripped
    return text


def stable_color(key: str) -> int:
    """颜色 = 稳定哈希（课程键）mod 6，同一课程在各页一致。"""
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return digest[0] % 6


def _teacher_set(teachers: object) -> set[str]:
    if isinstance(teachers, str):
        parts = re.split(r"[,，、/\s]+", teachers)
        return {part.strip() for part in parts if part and part.strip()}
    if isinstance(teachers, (list, tuple)):
        result: set[str] = set()
        for item in teachers:
            result |= _teacher_set(item)
        return result
    return set()


def align_courses(
    lms_courses: list[dict],
    timetable_courses: list[dict],
    slot_teachers: dict[str, set[str]] | None = None,
) -> tuple[list[dict], dict[str, str]]:
    slot_teachers = slot_teachers or {}

    tt_entries: list[dict] = []
    index: dict[str, list[int]] = {}
    for course in timetable_courses:
        kch = course.get("kch")
        name = course.get("name")
        if not kch or not name:
            continue
        key = f"kch:{kch}"
        teachers = _teacher_set(course.get("teacher")) | slot_teachers.get(kch, set())
        entry = {
            "key": key,
            "name": name,
            "teacher": "、".join(sorted(teachers)) or None,
            "color": stable_color(key),
            "code": kch,
            "lmsCourseId": None,
            "_teachers": teachers,
            "_matched": False,
        }
        tt_entries.append(entry)
        index.setdefault(normalize_name(name), []).append(len(tt_entries) - 1)

    course_keys: dict[str, str] = {}
    unmatched: list[dict] = []
    for course in lms_courses:
        lms_id = course.get("id")
        name = course.get("name")
        if lms_id is None or not name:
            continue
        candidates = index.get(normalize_name(name), [])
        target: dict | None = None
        if len(candidates) == 1:
            target = tt_entries[candidates[0]]
        elif len(candidates) > 1:
            teachers = _teacher_set(course.get("teachers"))
            hits = [
                tt_entries[i]
                for i in candidates
                if teachers and tt_entries[i]["_teachers"] & teachers
            ]
            if len(hits) == 1:
                target = hits[0]
        lms_id_text = str(lms_id)
        if target is not None and not target["_matched"]:
            target["_matched"] = True
            target["lmsCourseId"] = lms_id_text
            course_keys[lms_id_text] = target["key"]
        else:
            key = f"lms:{lms_id_text}"
            course_keys[lms_id_text] = key
            unmatched.append(
                {
                    "key": key,
                    "name": name,
                    "teacher": "、".join(sorted(_teacher_set(course.get("teachers")))) or None,
                    "color": stable_color(key),
                    "code": None,
                    "lmsCourseId": lms_id_text,
                }
            )

    courses: list[dict] = []
    for entry in tt_entries:
        courses.append(
            {
                "key": entry["key"],
                "name": entry["name"],
                "teacher": entry["teacher"],
                "color": entry["color"],
                "code": entry["code"],
                "lmsCourseId": entry["lmsCourseId"],
            }
        )
    courses.extend(unmatched)
    courses.sort(key=lambda c: c["name"] or "")
    return courses, course_keys
