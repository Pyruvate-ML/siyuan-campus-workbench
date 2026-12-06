"""应用装配（总体设计 §3.1 api / main）。

依赖方向：api → access / collector / auth / store；collector → adapters → vault。
演示模式不注册真实适配器，真实模式也不注册演示适配器（KD-06）。
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles

from . import config
from .access import guard  # noqa: F401 - 供路由依赖使用
from .adapters.base import SourceResult  # noqa: F401 - 类型导出
from .adapters.library import LibraryAdapter
from .adapters.lms import LmsAdapter
from .adapters.timetable import TimetableAdapter
from .api import errors
from .api.routes_access import router as access_router
from .api.routes_auth import router as auth_router
from .api.routes_data import router as data_router
from .api.routes_settings import router as settings_router
from .auth.cas_login import LoginDriver, LoginJobs
from .auth.renewal import AutoRenewer
from .collector.collector import Collector
from .domain.clock import now
from .store.db import Store
from .vault.credentials import CredentialStore
from .vault.vault import Vault

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

logger = logging.getLogger("siyuan")


def build_adapters(cfg: config.Config) -> dict:
    if cfg.demo:
        # REQ-010：演示模式只注册演示适配器（不发任何外部请求），真实源不在表内
        from .adapters.demo import demo_adapters

        return demo_adapters()
    return {
        "lms": LmsAdapter(),
        "library": LibraryAdapter(),
        "timetable": TimetableAdapter(),
    }


def create_app(
    cfg: config.Config | None = None,
    adapters: dict | None = None,
    driver: LoginDriver | None = None,
) -> FastAPI:
    cfg = cfg or config.Config()
    cfg.data_dir.mkdir(parents=True, exist_ok=True)

    store = Store(cfg.db_path)
    store.initialize()
    store.cleanup(now())

    vault = Vault(cfg.vault_path)
    # 自动续期凭据与会话分文件存放（NFR-07：密码不进保险箱；ISS-DS-124）
    credentials = CredentialStore(cfg.credentials_path)
    registry = build_adapters(cfg) if adapters is None else adapters
    collector = Collector(store, vault, registry, cfg)
    jobs = LoginJobs(vault, collector, driver, credentials)
    renewal = AutoRenewer(credentials, jobs, collector, cfg)
    collector.attach_renewal(renewal)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("思源一站启动 mode=%s bind=%s", cfg.mode, cfg.bind_host)
        yield

    app = FastAPI(title="思源一站", version=config.VERSION, lifespan=lifespan)
    app.state.config = cfg
    app.state.store = store
    app.state.vault = vault
    app.state.credentials = credentials
    app.state.collector = collector
    app.state.jobs = jobs
    app.state.renewal = renewal

    app.add_exception_handler(errors.ApiError, errors.api_error_handler)
    app.add_exception_handler(RequestValidationError, errors.validation_error_handler)

    for router in (data_router, auth_router, access_router, settings_router):
        app.include_router(router, prefix=config.API_PREFIX)

    if WEB_DIR.is_dir():
        app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
    return app
