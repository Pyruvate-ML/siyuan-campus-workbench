"""凭据保险箱（REQ-007 / REQ-009，NFR-07）。

只保存各源会话 Cookie / storage_state 与脱敏学号；**密码永不进入保险箱**。
落盘为 DPAPI 加密的单个二进制文件；无法解密或版本不符视为未登录（数据库设计）。
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

from ..domain.clock import iso, now
from . import dpapi

VAULT_VERSION = 1


def mask_account(account: str) -> str:
    """脱敏学号，如 2023******12（接口设计 §4.1）。"""
    text = (account or "").strip()
    if len(text) <= 4:
        return "*" * len(text)
    if len(text) <= 8:
        return text[:2] + "*" * (len(text) - 4) + text[-2:]
    return text[:4] + "*" * (len(text) - 6) + text[-2:]


class Vault:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._cache: dict | None = None

    # ------------------------------------------------------------------ IO
    def _empty(self) -> dict:
        return {
            "version": VAULT_VERSION,
            "account": None,
            "authenticatedAt": None,
            "sessions": {},
            "sessionOk": {},
        }

    def load(self) -> dict:
        with self._lock:
            if self._cache is not None:
                return self._cache
            if not self.path.exists():
                self._cache = self._empty()
                return self._cache
            try:
                raw = dpapi.unprotect(self.path.read_bytes())
                data = json.loads(raw.decode("utf-8"))
            except (dpapi.DpapiError, json.JSONDecodeError, OSError):
                self._cache = self._empty()
                return self._cache
            if data.get("version") != VAULT_VERSION:
                self._cache = self._empty()
                return self._cache
            self._cache = {**self._empty(), **data}
            return self._cache

    def save(self, data: dict) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
            cipher = dpapi.protect(payload)
            self.path.write_bytes(cipher)
            self._cache = data

    # -------------------------------------------------------------- 会话
    def set_sessions(self, sessions: dict[str, dict], account: str | None) -> None:
        data = self.load()
        data["sessions"] = {k: v for k, v in sessions.items() if v}
        data["sessionOk"] = {k: bool(v) for k, v in sessions.items()}
        data["account"] = mask_account(account) if account else data.get("account")
        data["authenticatedAt"] = iso(now())
        self.save(data)

    def session(self, source: str) -> dict | None:
        return (self.load().get("sessions") or {}).get(source) or None

    def has_any_session(self) -> bool:
        return bool(self.load().get("sessions"))

    def mark_source(self, source: str, ok: bool) -> None:
        data = self.load()
        ok_map = data.get("sessionOk") or {}
        ok_map[source] = ok
        data["sessionOk"] = ok_map
        if not ok:
            (data.get("sessions") or {}).pop(source, None)
        self.save(data)

    def session_state(self, sources: tuple[str, ...]) -> str:
        """none / active / partial（接口设计 §4.1）。"""
        data = self.load()
        sessions = data.get("sessions") or {}
        if not sessions:
            return "none"
        ok_map = data.get("sessionOk") or {}
        missing = [s for s in sources if not sessions.get(s) or ok_map.get(s) is False]
        return "partial" if missing else "active"

    def account(self) -> str | None:
        return self.load().get("account")

    def authenticated_at(self) -> str | None:
        return self.load().get("authenticatedAt")

    # -------------------------------------------------------------- 清除
    def clear(self) -> None:
        with self._lock:
            self._cache = self._empty()
            self.path.unlink(missing_ok=True)


def describe_age(authenticated_at: str | None, reference: datetime | None = None) -> str | None:
    if not authenticated_at:
        return None
    try:
        moment = datetime.fromisoformat(authenticated_at)
    except ValueError:
        return None
    delta = (reference or now()) - moment
    return f"{int(delta.total_seconds() // 60)} 分钟"
