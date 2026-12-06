"""配对码与设备令牌（REQ-002、接口设计 §3）。

配对码 6 位数字、5 分钟有效、一次性、错 5 次作废；库内只存哈希。
令牌 32 字节随机串，库内只存 sha256，可撤销。
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from .. import config
from ..api import errors
from ..domain.clock import iso, now, parse_iso


def hash_value(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def new_code() -> str:
    return f"{secrets.randbelow(10 ** config.PIN_LENGTH):0{config.PIN_LENGTH}d}"


def create_code(store) -> dict:
    """生成配对码；旧码立即作废（数据库设计：任一时刻最多 1 条有效）。"""
    code = new_code()
    expires = now() + timedelta(seconds=config.PIN_TTL_SECONDS)
    store.put_pairing_code(hash_value(code), iso(expires))
    return {"code": code, "expiresAt": iso(expires)}


def redeem(store, code: str, device_name: str) -> dict:
    record = store.pairing_code()
    if record is None:
        raise errors.ApiError(410, "PAIRING_EXPIRED", "配对码已过期")
    if record["used_at"]:
        raise errors.ApiError(410, "PAIRING_EXPIRED", "配对码已使用")
    expires = parse_iso(record["expires_at"])
    if expires is None or expires <= now():
        store.drop_pairing_code()
        raise errors.ApiError(410, "PAIRING_EXPIRED", "配对码已过期")
    if record["attempts"] >= config.PIN_MAX_ATTEMPTS:
        store.drop_pairing_code()
        raise errors.ApiError(429, "PAIRING_LOCKED", "配对码已作废")

    if hash_value(code) != record["code_hash"]:
        attempts = store.bump_pairing_attempts(record["code_hash"])
        if attempts >= config.PIN_MAX_ATTEMPTS:
            store.drop_pairing_code()
            raise errors.ApiError(429, "PAIRING_LOCKED", "配对码已作废")
        raise errors.ApiError(400, "PAIRING_INVALID", "配对码不正确")

    token = secrets.token_urlsafe(config.TOKEN_BYTES)
    device_id = f"d_{secrets.token_hex(6)}"
    created = iso(now())
    store.add_device(device_id, device_name.strip()[:40], hash_value(token), created)
    store.mark_pairing_used(record["code_hash"], created)
    store.drop_pairing_code()
    return {"deviceId": device_id, "token": token}
