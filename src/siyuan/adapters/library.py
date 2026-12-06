"""图书馆座位适配器（FR-C1～C4，REQ-017～020）。

2026-11-01 本人账号实测（ISS-DS-106）：
- 座位系统真实地址 `rg.lib.xjtu.edu.cn:8086`，经 WebVPN 代理为
  `https://webvpn.xjtu.edu.cn/http-8086/<enc>/`；
- `GET {base}qspace?floor=<楼层>` → `{"sp": {"<区域>": "<名称>"},
  "scount": {"<区域>": [总数, 空座]}}`；
- `GET {base}qseat?sp=<区域>` → `{"seat": {"<座位号>": 0|1}}`，0 为空座、1 已占。

两个接口的 `content-type` 都是 `text/html` 但响应体是 JSON，因此不走 JSON 类型校验。
区域读取失败标 `unread`，不计入空座率分母（BR-03、AC-13）。
"""

from __future__ import annotations

from .base import ReadOnlyClient, SourceResult, classify

SEAT_AVAILABLE = "0"
SEAT_OCCUPIED = "1"
STATUS_CODE = {
    "0": "available",
    "1": "occupied",
    "3": "occupied",
    "4": "occupied",
    "x": "unknown",
    "unknown": "unknown",
    "": "unknown",
}


def _as_int(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def _first(mapping: dict, keys: tuple[str, ...]):
    for key in keys:
        if key in mapping and mapping[key] not in (None, ""):
            return mapping[key]
    return None


def _find_list(payload, keys: tuple[str, ...]) -> list[dict] | None:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in keys:
            if isinstance(payload.get(key), list):
                return [row for row in payload[key] if isinstance(row, dict)]
        for value in payload.values():
            found = _find_list(value, keys)
            if found:
                return found
    return None


def parse_seat_status(value) -> str:
    text = str(value).strip().lower() if value is not None else ""
    return STATUS_CODE.get(text, "unknown")


def parse_areas(payload) -> list[dict]:
    """qspace → 区域与计数；主走实测结构，兼容旧版 rows 结构。"""
    if isinstance(payload, dict) and isinstance(payload.get("sp"), dict):
        counts = payload.get("scount") if isinstance(payload.get("scount"), dict) else {}
        areas = []
        for area_id, name in payload["sp"].items():
            if not area_id:
                continue
            raw = counts.get(area_id)
            total = available = None
            if isinstance(raw, (list, tuple)) and len(raw) >= 2:
                total, available = _as_int(raw[0]), _as_int(raw[1])
            areas.append(
                {
                    "id": str(area_id),
                    "name": str(name or area_id),
                    "total": total,
                    "available": available,
                    "occupied": None,
                }
            )
        return areas

    rows = _find_list(payload, ("areas", "space", "qspace", "list", "rows", "data")) or []
    areas = []
    for row in rows:
        area_id = _first(row, ("id", "sp", "areaId", "spaceId", "no"))
        if area_id is None:
            continue
        areas.append(
            {
                "id": str(area_id),
                "name": str(_first(row, ("name", "areaName", "spmc", "title")) or f"区域 {area_id}"),
                "total": _as_int(_first(row, ("total", "sum", "count", "zwzs", "seatCount"))),
                "available": _as_int(_first(row, ("available", "free", "empty", "kzsl", "usable"))),
                "occupied": _as_int(_first(row, ("occupied", "used", "yzsl", "booked"))),
            }
        )
    return areas


def parse_seats(payload) -> list[dict]:
    """qseat → 座位三态；无法识别的编码一律未知（AC-14）。"""
    if isinstance(payload, dict) and isinstance(payload.get("seat"), dict):
        seats = []
        for number, value in payload["seat"].items():
            text = str(number).strip()
            if not text:
                continue
            if value == 0 or value == "0":
                status = "available"
            elif value == 1 or value == "1":
                status = "occupied"
            else:
                status = "unknown"
            seats.append({"number": text, "status": status})
        return seats

    rows = _find_list(payload, ("seats", "qseat", "list", "rows", "data")) or []
    seats = []
    for row in rows:
        number = _first(row, ("number", "no", "seatNo", "id", "name", "zwbh"))
        if number is None or str(number).strip() == "":
            continue
        status = _first(row, ("status", "state", "zt", "ztm", "usable"))
        if status is None and "booked" in row:
            status = "1" if row.get("booked") else "0"
        seats.append({"number": str(number).strip(), "status": parse_seat_status(status)})
    return seats


def _response_counts(payload, area_id: str) -> tuple[int | None, int | None] | None:
    """qseat 响应自带同批次的 `scount`，用它校验可避免两次请求之间的实时漂移。"""
    counts = payload.get("scount") if isinstance(payload, dict) else None
    if not isinstance(counts, dict):
        return None
    raw = counts.get(area_id)
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        return None
    total, available = _as_int(raw[0]), _as_int(raw[1])
    if total is None or available is None:
        return None
    return total, available


def _counts_valid(seats: list[dict], area: dict, payload=None) -> bool:
    """座位格数量与计数必须一致，否则视为未读取（不猜分母）。"""
    expected = _response_counts(payload, area["id"]) if payload is not None else None
    total, available = expected if expected else (area.get("total"), area.get("available"))
    if total is None:
        return True
    if total != len(seats):
        return False
    if available is not None:
        if sum(1 for seat in seats if seat["status"] == "available") != available:
            return False
    return True


class LibraryAdapter:
    source = "library"

    def __init__(self, transport=None):
        self._transport = transport

    async def fetch(self, session: dict) -> SourceResult:
        base = (session.get("seat_base") or "").strip()
        floors_conf = session.get("floors") or []
        if not base or not floors_conf:
            # 没有座位会话 = 需要登录，不是「请求失败」。会话失效时采集器会清掉这条会话，
            # 若这里报 failed，界面就会从「需登录」退化成「失败」，登录入口也跟着消失
            # （ISS-DS-123）。
            return SourceResult.needs_login("座位系统需要登录")
        if not base.endswith("/"):
            base += "/"

        client = ReadOnlyClient(cookies=session.get("cookies") or {}, transport=self._transport)
        floors: list[dict] = []
        unread: list[str] = []
        interrupted: SourceResult | None = None

        for floor in floors_conf:
            floor_id = str(floor.get("id"))
            try:
                response = await client.get(f"{base}qspace", params={"floor": floor_id, "lang": "zh"})
            except Exception:
                unread.append(floor_id)
                continue
            stopped = classify(response, expect_json=False)
            if stopped is not None:
                return stopped
            try:
                areas_conf = parse_areas(response.json())
            except ValueError:
                unread.append(floor_id)
                continue
            if not areas_conf:
                unread.append(floor_id)
                continue

            areas = []
            for area in areas_conf:
                entry = {
                    "id": area["id"],
                    "name": area["name"],
                    "state": "unread",
                    "seats": [],
                }
                try:
                    seats_response = await client.get(
                        f"{base}qseat", params={"sp": area["id"], "lang": "zh"}
                    )
                    stopped = classify(seats_response, expect_json=False)
                    if stopped is not None:
                        interrupted = stopped
                        break
                    seat_payload = seats_response.json()
                    seats = parse_seats(seat_payload)
                    if _counts_valid(seats, area, seat_payload):
                        entry["state"] = "read"
                        entry["seats"] = seats
                    else:
                        unread.append(area["id"])
                except ValueError:
                    unread.append(area["id"])
                except Exception:
                    unread.append(area["id"])
                areas.append(entry)
            if interrupted is not None:
                return interrupted
            floors.append(
                {"id": floor_id, "name": floor.get("name") or f"{floor_id} 层", "areas": areas}
            )

        payload = {"name": session.get("name") or "图书馆", "floors": floors}
        if unread:
            return SourceResult.partial(payload, f"{len(unread)} 个区域未读取")
        return SourceResult.ok(payload)
