"""启动配置（总体设计 §3.1 config / 接口设计 §2）。

只读取启动参数与环境变量，不含业务逻辑。
"""

from __future__ import annotations

import os
import socket
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "SiyuanOne"
API_PREFIX = "/api/v1"
VERSION = "0.1.0"

SOURCES: tuple[str, ...] = ("lms", "library", "timetable")

# 接口设计 §4.1：新鲜度阈值（秒）
FRESHNESS: dict[str, int] = {"lms": 60, "library": 300, "timetable": 86400}
# 总体设计 §5.3 / NFR-13：最小采集间隔（秒）
MIN_INTERVAL: dict[str, int] = {"lms": 60, "library": 300, "timetable": 86400}
# 总体设计 §4：各源独立超时（秒）
SOURCE_TIMEOUT: dict[str, float] = {"lms": 20.0, "library": 120.0, "timetable": 20.0}

SNAPSHOT_SCHEMA_VERSION = 1

PIN_LENGTH = 6
PIN_TTL_SECONDS = 300
PIN_MAX_ATTEMPTS = 5
TOKEN_BYTES = 32
SNAPSHOT_RETENTION_DAYS = 7


def default_data_dir() -> Path:
    """总体设计 KD-08：运行数据放在代码目录之外。"""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / APP_NAME


def local_ip_addresses() -> set[str]:
    """本机局域网 IPv4 列表，用于 Host 白名单（接口设计 §2）。"""
    found: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("223.5.5.5", 80))
            found.add(sock.getsockname()[0])
        finally:
            sock.close()
    except OSError:
        pass
    return {ip for ip in found if not ip.startswith("127.")}


@dataclass(slots=True)
class Config:
    port: int = 8089
    lan: bool = False
    demo: bool = False
    data_dir: Path = None  # type: ignore[assignment]
    log_dir: Path = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.data_dir is None:
            self.data_dir = default_data_dir()
        self.data_dir = Path(self.data_dir)
        if self.log_dir is None:
            self.log_dir = self.data_dir / "logs"
        self.log_dir = Path(self.log_dir)

    # ---- 路径 ----
    @property
    def db_path(self) -> Path:
        # 数据库设计：真实与演示物理隔离（KD-06）
        return self.data_dir / ("demo.db" if self.demo else "siyuan.db")

    @property
    def vault_path(self) -> Path:
        return self.data_dir / ("demo_vault.bin" if self.demo else "vault.bin")

    @property
    def credentials_path(self) -> Path:
        """自动续期凭据（DPAPI 加密，ISS-DS-124）。

        与保险箱分文件：会话可丢弃，密码只在用户显式同意时才存在，
        两者生命周期不同，清除其中一个不该影响另一个。
        """
        return self.data_dir / ("demo_credentials.bin" if self.demo else "credentials.bin")

    # ---- 模式 ----
    @property
    def mode(self) -> str:
        return "demo" if self.demo else "live"

    @property
    def bind_host(self) -> str:
        return "0.0.0.0" if self.lan else "127.0.0.1"

    # ---- 访问控制 ----
    @property
    def allowed_host_ips(self) -> set[str]:
        hosts = {"127.0.0.1", "localhost", "::1"}
        if self.lan:
            hosts |= local_ip_addresses()
            hosts.add(os.environ.get("SIYUAN_LAN_IP", ""))
        return {h for h in hosts if h}

    def timeout(self, source: str) -> float:
        return SOURCE_TIMEOUT.get(source, 20.0)

    def min_interval(self, source: str) -> int:
        return MIN_INTERVAL.get(source, 60)

    def freshness(self, source: str) -> int:
        return FRESHNESS.get(source, 60)
