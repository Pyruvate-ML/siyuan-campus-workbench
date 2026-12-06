"""本机自动续期凭据（ISS-DS-124，用户显式授权）。

与凭据保险箱分开落盘，边界是刻意的：

- `vault.bin` 只放会话（REQ-007 / NFR-07：密码永不进保险箱）；
- `credentials.bin` 只放「用户明确同意保存在本机、用于会话过期后自动重新登录」的
  学号与密码，落盘用 Windows DPAPI 按当前 Windows 用户加密，位置在数据目录
  （默认 `%LOCALAPPDATA%\\SiyuanOne\\`，代码目录与协作工作区之外），因此不会被
  提交、不会进入批次快照；
- 对外只暴露脱敏学号与保存时间；明文只在 `AutoRenewer` 交给登录驱动的那一刻出现，
  不写日志、不进任务对象、不回显给任何接口。

删除（`DELETE /api/v1/auth/credentials` 或「退出并清除」）后文件立即消失，
没有备份副本。
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from ..domain.clock import iso, now
from . import dpapi
from .vault import mask_account

CREDENTIAL_VERSION = 1


class CredentialError(RuntimeError):
    """DPAPI 不可用，或凭据文件无法解密。"""


class CredentialStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._cache: dict | None = None
        self._loaded = False

    # ------------------------------------------------------------------ IO
    def load(self) -> dict | None:
        """返回 `{version, account, secret, savedAt}`；无凭据或不可解密返回 None。

        只有 `pair()` 与内部流程会拿到 `secret`，其余调用方请用 `info()`。
        """
        with self._lock:
            if self._loaded:
                return self._cache
            self._loaded = True
            if not self.path.exists():
                self._cache = None
                return None
            try:
                raw = dpapi.unprotect(self.path.read_bytes())
                data = json.loads(raw.decode("utf-8"))
            except (dpapi.DpapiError, json.JSONDecodeError, OSError, UnicodeDecodeError):
                # 换机器 / 换 Windows 用户 / 文件损坏：一律视为没有凭据，不猜不修
                self._cache = None
                return None
            if not isinstance(data, dict) or data.get("version") != CREDENTIAL_VERSION:
                self._cache = None
                return None
            account = data.get("account")
            secret = data.get("secret")
            if not isinstance(account, str) or not isinstance(secret, str) or not secret:
                self._cache = None
                return None
            self._cache = {
                "version": CREDENTIAL_VERSION,
                "account": account,
                "secret": secret,
                "savedAt": data.get("savedAt"),
            }
            return self._cache

    def save(self, account: str, secret: str) -> dict:
        text = (account or "").strip()
        if not text or not secret:
            raise CredentialError("学号与密码都不能为空")
        if not dpapi.available():
            raise CredentialError("本机凭据仅支持 Windows 桌面端")
        payload = {
            "version": CREDENTIAL_VERSION,
            "account": text,
            "secret": secret,
            "savedAt": iso(now()),
        }
        with self._lock:
            try:
                cipher = dpapi.protect(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
            except dpapi.DpapiError as exc:
                raise CredentialError("本机加密不可用，无法保存") from exc
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # 先写临时文件再替换：中途失败不会留下半个凭据文件
            temp = self.path.with_suffix(".tmp")
            temp.write_bytes(cipher)
            temp.replace(self.path)
            self._cache = payload
            self._loaded = True
        return self.info()

    def clear(self) -> None:
        with self._lock:
            self._cache = None
            self._loaded = True
            self.path.unlink(missing_ok=True)
            self.path.with_suffix(".tmp").unlink(missing_ok=True)

    # --------------------------------------------------------------- 查询
    def has(self) -> bool:
        return self.load() is not None

    def pair(self) -> tuple[str, str] | None:
        """仅供自动续期：返回 `(account, secret)`，失效时 None。"""
        data = self.load()
        if not data:
            return None
        return data["account"], data["secret"]

    def info(self) -> dict:
        """对外投影：脱敏学号 + 保存时间，绝不包含密码。"""
        data = self.load()
        if not data:
            return {"saved": False, "account": None, "savedAt": None}
        return {
            "saved": True,
            "account": mask_account(data["account"]),
            "savedAt": data.get("savedAt"),
        }
