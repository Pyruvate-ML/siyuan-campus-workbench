"""座位统计（接口设计 §4.5，REQ-017～020）。

分母口径按 规则决策记录 RD-02 收敛，三个数互不替代：

- `readTotal`：已读取区域返回的全部座位数（含 unknown），未读取区域整块不计；
  只用于「已读取」展示（REQ-017）与区域 `total`。
- `knownTotal`：`available + occupied`，状态可判定的已读取座位数。
- `rate`：`available / knownTotal`，`knownTotal == 0` 时为 None。

`unknown`（含编码异常）不进 `rate` 分母（REQ-018），未读取区域不贡献任何计数（REQ-020）。
"""

from __future__ import annotations

SEAT_STATES = ("available", "occupied", "unknown")


def normalize_seat_status(raw: object) -> str:
    """外部状态编码 → 三态；无法识别一律未知（AC-14）。"""
    if isinstance(raw, str):
        value = raw.strip().lower()
        if value in SEAT_STATES:
            return value
    return "unknown"


def _floor_stats(areas: list[dict]) -> dict:
    available = occupied = unknown = read_total = 0
    read_areas = 0
    for area in areas:
        if area.get("state") != "read":
            continue
        seats = area.get("seats") or []
        read_areas += 1
        for seat in seats:
            read_total += 1
            status = normalize_seat_status(seat.get("status"))
            if status == "available":
                available += 1
            elif status == "occupied":
                occupied += 1
            else:
                unknown += 1
    known = available + occupied  # RD-02：rate 的唯一分母
    rate = round(available / known, 3) if known else None
    if not areas or read_areas == 0:
        coverage = "none"
    elif read_areas == len(areas):
        coverage = "full"
    else:
        coverage = "partial"
    return {
        "available": available,
        "occupied": occupied,
        "unknown": unknown,
        "readTotal": read_total,
        "knownTotal": known,
        "rate": rate,
        "coverage": coverage,
    }


def build_library_summary(payload: dict, captured_at: str) -> dict:
    """楼层按空座率降序；rate 为 null 的排最后（FR-C1）。"""
    floors: list[dict] = []
    for floor in payload.get("floors") or []:
        areas = floor.get("areas") or []
        stats = _floor_stats(areas)
        floor_summary = {
            "id": floor.get("id"),
            "name": floor.get("name"),
            **stats,
            "areas": [
                _area_summary(area)
                for area in areas
            ],
        }
        floors.append(floor_summary)
    floors.sort(key=lambda f: (f["rate"] is None, -(f["rate"] or 0.0), f["name"] or ""))
    return {
        "name": payload.get("name") or "图书馆",
        "capturedAt": captured_at,
        "floors": floors,
    }


def _area_summary(area: dict) -> dict:
    state = "read" if area.get("state") == "read" else "unread"
    if state == "unread":
        return {
            "id": area.get("id"),
            "name": area.get("name"),
            "state": "unread",
            "available": None,
            "occupied": None,
            "unknown": None,
            "total": None,
        }
    stats = _floor_stats([{**area, "state": "read"}])
    return {
        "id": area.get("id"),
        "name": area.get("name"),
        "state": "read",
        "available": stats["available"],
        "occupied": stats["occupied"],
        "unknown": stats["unknown"],
        "total": stats["readTotal"],
    }


def build_floor_seats(payload: dict, floor_id: str, captured_at: str) -> dict | None:
    """楼层明细（REQ-018/019）；未读取区域仍返回，但 seats 为空。"""
    for floor in payload.get("floors") or []:
        if floor.get("id") != floor_id:
            continue
        areas = []
        for area in floor.get("areas") or []:
            read = area.get("state") == "read"
            areas.append(
                {
                    "id": area.get("id"),
                    "name": area.get("name"),
                    "state": "read" if read else "unread",
                    "seats": [
                        {
                            "number": str(seat.get("number")),
                            "status": normalize_seat_status(seat.get("status")),
                        }
                        for seat in (area.get("seats") or [])
                        if read and seat.get("number") is not None
                    ],
                }
            )
        return {"floorId": floor_id, "capturedAt": captured_at, "areas": areas}
    return None
