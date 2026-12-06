"""Windows DPAPI 封装（NFR-07，总体设计 §10 已验证）。

只用标准库 ctypes 调 `CryptProtectData` / `CryptUnprotectData`，
密钥由当前 Windows 用户绑定，无需自行管理。
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

CRYPTPROTECT_UI_FORBIDDEN = 0x1


class DpapiError(RuntimeError):
    """DPAPI 不可用或加解密失败。"""


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _to_blob(data: bytes) -> tuple[_DATA_BLOB, ctypes.Array]:
    buffer = ctypes.create_string_buffer(data, len(data))
    blob = _DATA_BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    return blob, buffer


def available() -> bool:
    return sys.platform == "win32"


def _crypt32():
    if not available():
        raise DpapiError("DPAPI 仅在 Windows 上可用")
    return ctypes.windll.crypt32


def protect(data: bytes, description: str = "SiyuanOne") -> bytes:
    blob_in, _buffer = _to_blob(data)
    blob_out = _DATA_BLOB()
    ok = _crypt32().CryptProtectData(
        ctypes.byref(blob_in),
        description,
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(blob_out),
    )
    if not ok:
        raise DpapiError(f"CryptProtectData 失败：{ctypes.GetLastError()}")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def unprotect(data: bytes) -> bytes:
    blob_in, _buffer = _to_blob(data)
    blob_out = _DATA_BLOB()
    ok = _crypt32().CryptUnprotectData(
        ctypes.byref(blob_in),
        None,
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(blob_out),
    )
    if not ok:
        raise DpapiError(f"CryptUnprotectData 失败：{ctypes.GetLastError()}")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)
