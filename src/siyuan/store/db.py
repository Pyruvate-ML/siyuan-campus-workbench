"""SQLite 访问层（数据库设计 v0.1）。

只负责存储事实与状态；判定、统计、对齐由 `domain` 计算，加密由 `vault` 负责。
运行数据在代码目录之外（KD-08），真实库与演示库物理隔离（KD-06）。
"""

from __future__ import annotations

import functools
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from .. import config
from ..domain.clock import iso

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
CODE_SCHEMA_VERSION = 1

MIGRATION_HINT = "数据库版本高于本程序版本，请升级程序后再启动。"


class SchemaError(RuntimeError):
    """数据库结构版本不可用（数据库设计「迁移」）。"""


class Store:
    def __init__(self, db_path: Path):
        self.path = Path(db_path)
        # SQLite 只有单写者：多个线程同时开写事务会在 WAL 下偶发
        # "attempt to write a readonly database"，写入统一串行化（ISS-DS-113）
        self._write_lock = threading.RLock()
        # 已解析快照的内存副本：座位载荷接近 1MB，每次 /bootstrap 都反序列化
        # 会让读快照 P95 抖动到数百毫秒（ISS-DS-113 / NFR-02）。
        # 键为来源，值为 snapshot() 的返回结构，用 captured_at 判定是否过期。
        self._parsed: dict[str, dict] = {}

    @staticmethod
    def _serialized(func):
        """写方法串行化：SQLite 单写者，避免并发写事务互踢。"""

        @functools.wraps(func)
        def wrapper(self, *args, **kwargs):
            with self._write_lock:
                return func(self, *args, **kwargs)

        return wrapper

    # ------------------------------------------------------------------ 基础
    @contextmanager
    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=3.0)
        conn.row_factory = sqlite3.Row
        try:
            # journal_mode 是写模式切换，只在 initialize() 设置一次；
            # 每条连接重复设置会在并发读写时抢排他锁，造成几百毫秒抖动（ISS-DS-113）
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA busy_timeout = 3000")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @_serialized
    def initialize(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > CODE_SCHEMA_VERSION:
                raise SchemaError(MIGRATION_HINT)
            conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            for source in config.SOURCES:
                conn.execute(
                    "INSERT OR IGNORE INTO source_state (source, last_result, running) "
                    "VALUES (?, 'never', 0)",
                    (source,),
                )
            # 进程启动时采集标志全部重置（数据库设计）
            conn.execute("UPDATE source_state SET running = 0")

    def close(self) -> None:
        for suffix in ("", "-wal", "-shm"):
            leftover = Path(str(self.path) + suffix)
            if suffix and leftover.exists():
                leftover.unlink(missing_ok=True)

    # ------------------------------------------------------------ 源状态
    def source_states(self) -> dict[str, dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT source, last_result, last_attempt_at, message, running FROM source_state"
            ).fetchall()
        states = {}
        for row in rows:
            states[row["source"]] = {
                "last_result": row["last_result"],
                "last_attempt_at": row["last_attempt_at"],
                "message": row["message"],
                "running": bool(row["running"]),
            }
        return states

    @_serialized
    def set_source_result(
        self,
        source: str,
        result: str,
        attempt_at: str,
        message: str | None = None,
        running: bool = False,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE source_state SET last_result = ?, last_attempt_at = ?, "
                "message = ?, running = ? WHERE source = ?",
                (result, attempt_at, (message or None), 1 if running else 0, source),
            )

    @_serialized
    def set_running(self, source: str, running: bool) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE source_state SET running = ? WHERE source = ?",
                (1 if running else 0, source),
            )

    # ------------------------------------------------------------- 快照
    def snapshot_meta(self, source: str) -> dict | None:
        """只取快照元信息，避免为了判断新鲜度反序列化近 1MB 的座位载荷。"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT captured_at, status, schema_version FROM snapshot WHERE source = ?",
                (source,),
            ).fetchone()
        if row is None or row["schema_version"] != config.SNAPSHOT_SCHEMA_VERSION:
            return None
        return {"captured_at": row["captured_at"], "status": row["status"]}

    def snapshot(self, source: str) -> dict | None:
        """取快照；命中内存副本时不再读 1MB 载荷与反序列化（NFR-02）。"""
        meta = self.snapshot_meta(source)
        if meta is None:
            self._parsed.pop(source, None)
            return None
        cached = self._parsed.get(source)
        if cached is not None and cached["captured_at"] == meta["captured_at"]:
            return cached
        with self._connect() as conn:
            row = conn.execute(
                "SELECT captured_at, status, schema_version, payload FROM snapshot WHERE source = ?",
                (source,),
            ).fetchone()
        if row is None:
            self._parsed.pop(source, None)
            return None
        if row["schema_version"] != config.SNAPSHOT_SCHEMA_VERSION:
            # 快照是可再生缓存，版本不符视为无快照（数据库设计）
            self._parsed.pop(source, None)
            return None
        try:
            payload = json.loads(row["payload"])
        except json.JSONDecodeError:
            self._parsed.pop(source, None)
            return None
        result = {
            "captured_at": row["captured_at"],
            "status": row["status"],
            "payload": payload,
        }
        self._parsed[source] = result
        return result

    @_serialized
    def put_snapshot(self, source: str, captured_at: str, status: str, payload: dict) -> None:
        """成功时同一事务内替换快照并更新状态（失败不覆盖快照）。"""
        self._parsed.pop(source, None)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO snapshot (source, captured_at, status, schema_version, payload) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(source) DO UPDATE SET captured_at = excluded.captured_at, "
                "status = excluded.status, schema_version = excluded.schema_version, "
                "payload = excluded.payload",
                (
                    source,
                    captured_at,
                    status,
                    config.SNAPSHOT_SCHEMA_VERSION,
                    json.dumps(payload, ensure_ascii=False),
                ),
            )
            conn.execute(
                "UPDATE source_state SET last_result = ?, last_attempt_at = ?, message = NULL, "
                "running = 0 WHERE source = ?",
                (status, captured_at, source),
            )

    def delete_snapshot(self, source: str) -> None:
        self._parsed.pop(source, None)
        with self._connect() as conn:
            conn.execute("DELETE FROM snapshot WHERE source = ?", (source,))

    # ------------------------------------------------------------- 设备
    def add_device(self, device_id: str, name: str, token_hash: str, created_at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO device (id, name, token_hash, created_at) VALUES (?, ?, ?, ?)",
                (device_id, name, token_hash, created_at),
            )

    def devices(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name, created_at, last_seen_at FROM device "
                "WHERE revoked_at IS NULL ORDER BY created_at ASC"
            ).fetchall()
        return [
            {
                "id": row["id"],
                "name": row["name"],
                "createdAt": row["created_at"],
                "lastSeenAt": row["last_seen_at"],
            }
            for row in rows
        ]

    def device_by_token_hash(self, token_hash: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, name, created_at, last_seen_at, revoked_at FROM device "
                "WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
        if row is None or row["revoked_at"] is not None:
            return None
        return {
            "id": row["id"],
            "name": row["name"],
            "createdAt": row["created_at"],
            "lastSeenAt": row["last_seen_at"],
        }

    def touch_device(self, device_id: str, seen_at: str) -> None:
        """每次通过校验更新，最多每分钟写一次（数据库设计）。"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT last_seen_at FROM device WHERE id = ?", (device_id,)
            ).fetchone()
            if row is not None and row["last_seen_at"]:
                try:
                    last = datetime.fromisoformat(row["last_seen_at"])
                    if (datetime.fromisoformat(seen_at) - last).total_seconds() < 60:
                        return
                except ValueError:
                    pass
            conn.execute(
                "UPDATE device SET last_seen_at = ? WHERE id = ?", (seen_at, device_id)
            )

    def revoke_device(self, device_id: str, revoked_at: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE device SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                (revoked_at, device_id),
            )
            return cursor.rowcount > 0

    # --------------------------------------------------------- 配对码
    def put_pairing_code(self, code_hash: str, expires_at: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM pairing_code")
            conn.execute(
                "INSERT INTO pairing_code (code_hash, expires_at) VALUES (?, ?)",
                (code_hash, expires_at),
            )

    def pairing_code(self) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT code_hash, expires_at, attempts, used_at FROM pairing_code LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        return {
            "code_hash": row["code_hash"],
            "expires_at": row["expires_at"],
            "attempts": row["attempts"],
            "used_at": row["used_at"],
        }

    def bump_pairing_attempts(self, code_hash: str) -> int:
        with self._connect() as conn:
            conn.execute(
                "UPDATE pairing_code SET attempts = attempts + 1 WHERE code_hash = ?",
                (code_hash,),
            )
            row = conn.execute(
                "SELECT attempts FROM pairing_code WHERE code_hash = ?", (code_hash,)
            ).fetchone()
        return int(row["attempts"]) if row else 0

    def mark_pairing_used(self, code_hash: str, used_at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE pairing_code SET used_at = ? WHERE code_hash = ?", (used_at, code_hash)
            )

    def drop_pairing_code(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM pairing_code")

    # ------------------------------------------------------------ 设置
    def get_setting(self, key: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM setting WHERE key = ?", (key,)).fetchone()
        if row is None:
            return None
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return None

    @_serialized
    def set_setting(self, key: str, value: dict) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO setting (key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
                "updated_at = excluded.updated_at",
                (key, json.dumps(value, ensure_ascii=False), iso_now()),
            )

    def setting_row(self, key: str) -> dict | None:
        """取值与写入时间（`Settings.periodProfile.updatedAt` 需要）。"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value, updated_at FROM setting WHERE key = ?", (key,)
            ).fetchone()
        if row is None:
            return None
        try:
            value = json.loads(row["value"])
        except json.JSONDecodeError:
            return None
        return {"value": value, "updated_at": row["updated_at"]}

    @_serialized
    def delete_setting(self, key: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM setting WHERE key = ?", (key,))

    # ------------------------------------------------------- 清理与清除
    @_serialized
    def cleanup(self, reference: datetime, days: int = config.SNAPSHOT_RETENTION_DAYS) -> None:
        """7 天留存（NFR-09）：启动与每次采集后执行。"""
        threshold = iso(reference - timedelta(days=days))
        with self._connect() as conn:
            conn.execute("DELETE FROM snapshot WHERE captured_at < ?", (threshold,))
            conn.execute(
                "DELETE FROM pairing_code WHERE expires_at < ? OR used_at IS NOT NULL",
                (iso(reference),),
            )
            conn.execute(
                "DELETE FROM device WHERE revoked_at IS NOT NULL AND revoked_at < ?",
                (threshold,),
            )

    @_serialized
    def clear_all(self) -> None:
        """FR-S9：清空会话、快照、设备与配对码（settings.clear 调用）。"""
        self._parsed.clear()
        with self._connect() as conn:
            conn.execute("DELETE FROM snapshot")
            conn.execute("DELETE FROM device")
            conn.execute("DELETE FROM pairing_code")
            conn.execute(
                "UPDATE source_state SET last_result = 'never', last_attempt_at = NULL, "
                "message = NULL, running = 0"
            )

    def wipe_database_files(self) -> None:
        """删除库文件（含 -wal / -shm），随后重新初始化空库（FR-S9 / AC-17）。"""
        self._parsed.clear()
        for suffix in ("-wal", "-shm", ""):
            Path(str(self.path) + suffix).unlink(missing_ok=True)
        self.initialize()


def iso_now() -> str:
    from ..domain.clock import now

    return iso(now())
