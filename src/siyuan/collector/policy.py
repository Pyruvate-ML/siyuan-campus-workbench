"""采集策略：状态判定与最小间隔（接口设计 §4.1「状态判定」）。"""

from __future__ import annotations

from datetime import datetime

from ..domain.clock import parse_iso

TERMINAL = ("needs_login", "captcha", "failed")


def derive_state(
    last_result: str | None,
    captured_at: str | None,
    reference: datetime,
    freshness: int,
) -> str:
    if last_result in TERMINAL:
        return last_result
    if not captured_at:
        return "never"
    if last_result == "partial":
        return "partial"
    moment = parse_iso(captured_at)
    if moment is None:
        return "never"
    if (reference - moment).total_seconds() > freshness:
        return "stale"
    return "ok"


def within_min_interval(last_attempt_at: str | None, min_interval: int, reference: datetime) -> bool:
    moment = parse_iso(last_attempt_at) if isinstance(last_attempt_at, str) else None
    if moment is None:
        return False
    return (reference - moment).total_seconds() < min_interval
