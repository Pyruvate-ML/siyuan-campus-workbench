"""访问守卫（REQ-002、接口设计 §2、总体设计 §6）。

判定顺序：Host 白名单 → 写请求 Origin 同源 → 本机 / 设备令牌 / 匿名。
本机 = TCP 对端为回环地址且 Host 为本机名；设备 = 有效 Bearer 令牌（只读与刷新）。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from fastapi import Request

from ..api import errors
from ..domain.clock import iso, now

LOOPBACK = {"127.0.0.1", "::1", "localhost"}
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(slots=True)
class Identity:
    kind: str  # local | device | anon
    device_id: str | None = None

    @property
    def is_local(self) -> bool:
        return self.kind == "local"

    @property
    def allowed(self) -> bool:
        return self.kind in ("local", "device")


def _hostname(request: Request) -> str:
    raw = request.headers.get("host") or ""
    host = raw.strip().lower()
    if host.startswith("["):  # [::1]:8089
        return host[1 : host.find("]")] if "]" in host else host
    return host.split(":")[0]


def _client_ip(request: Request) -> str:
    client = request.client
    return (client.host if client else "") or ""


def check_host(request: Request) -> str:
    hostname = _hostname(request)
    allowed = request.app.state.config.allowed_host_ips
    if hostname not in allowed:
        raise errors.bad_host()
    return hostname


def check_origin(request: Request) -> None:
    if request.method.upper() not in WRITE_METHODS:
        return
    origin = request.headers.get("origin")
    if not origin:
        return
    normalized = origin.strip().lower()
    for prefix in ("http://", "https://"):
        if normalized.startswith(prefix):
            normalized = normalized[len(prefix) :]
            break
    expected = (request.headers.get("host") or "").strip().lower()
    if normalized != expected:
        raise errors.bad_origin()


def _token_hash(request: Request) -> str | None:
    header = request.headers.get("authorization") or ""
    if not header.lower().startswith("bearer "):
        return None
    token = header[7:].strip()
    if not token:
        return None
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def resolve(request: Request) -> Identity:
    check_host(request)
    check_origin(request)

    hostname = _hostname(request)
    if _client_ip(request) in LOOPBACK and hostname in LOOPBACK:
        return Identity("local")

    token_hash = _token_hash(request)
    if token_hash:
        store = request.app.state.store
        device = store.device_by_token_hash(token_hash)
        if device is not None:
            store.touch_device(device["id"], iso(now()))
            return Identity("device", device["id"])
    return Identity("anon")


def require_local(request: Request) -> Identity:
    identity = resolve(request)
    if identity.is_local:
        return identity
    if identity.kind == "device":
        raise errors.local_only()
    raise errors.unauthorized()


def require_device(request: Request) -> Identity:
    identity = resolve(request)
    if identity.allowed:
        return identity
    raise errors.unauthorized()
