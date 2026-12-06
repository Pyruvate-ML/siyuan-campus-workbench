"""启动入口：python run.py [--lan] [--demo] [--port 8089] [--data-dir PATH]"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent))

from siyuan import config  # noqa: E402
from siyuan.main import create_app  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="思源一站 · 本地聚合后端")
    parser.add_argument("--lan", action="store_true", help="允许局域网只读访问（需配对方可读）")
    parser.add_argument("--demo", action="store_true", help="演示模式（独立数据库，V1.1）")
    parser.add_argument("--port", type=int, default=8089)
    parser.add_argument("--data-dir", type=Path, default=None, help="运行数据目录")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    cfg = config.Config(port=args.port, lan=args.lan, demo=args.demo, data_dir=args.data_dir)
    if cfg.demo:
        logging.getLogger("siyuan").warning(
            "演示模式：只加载演示数据（独立 demo.db，不发起任何外部请求）"
        )
    app = create_app(cfg)
    logging.getLogger("siyuan").info(
        "访问地址 http://%s:%s （数据目录 %s）",
        "127.0.0.1" if not cfg.lan else "<本机IP>",
        cfg.port,
        cfg.data_dir,
    )
    uvicorn.run(app, host=cfg.bind_host, port=cfg.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
