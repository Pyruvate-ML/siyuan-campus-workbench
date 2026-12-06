"""三源采集编排（REQ-003/004/005/006，总体设计 §5.2）。

每源独立超时、独立锁、最小采集间隔；某源完成即写入，不等最慢的源。
真实模式只注册真实适配器，代码层面不可能混入演示数据（KD-06）。
"""

from __future__ import annotations

import asyncio
import logging

from .. import config
from ..domain.clock import iso, now
from ..vault.vault import Vault
from . import policy

logger = logging.getLogger("siyuan.collector")


class Collector:
    def __init__(self, store, vault: Vault, adapters: dict, cfg: config.Config):
        self.store = store
        self.vault = vault
        self.adapters = adapters
        self.cfg = cfg
        self._locks = {source: asyncio.Lock() for source in config.SOURCES}
        self._tasks: set[asyncio.Task] = set()
        # 会话过期后的自动重登（ISS-DS-124）；由装配层注入，未注入时行为与旧版一致
        self.renewal = None
        # 清除（REQ-009）会推进 epoch：在途采集发现 epoch 变了就丢弃结果，
        # 否则「退出并清除」之后旧数据会被写回快照
        self._epoch = 0

    def attach_renewal(self, renewal) -> None:
        self.renewal = renewal

    def _renew(self, source: str, reason: str) -> bool:
        if self.renewal is None:
            return False
        return self.renewal.request(source, reason)

    def renew_expired(self, sources: list[str] | None = None) -> list[str]:
        """为「上次结果就是需登录」的源触发自动重登，返回真正启动的源（ISS-DS-124）。

        进页面（`/bootstrap`）时调用：用户不需要先点刷新，页面自己开始自愈。
        是否真的启动由 `AutoRenewer` 决定（冷却、并发、是否存了凭据）。
        """
        if self.renewal is None:
            return []
        states = self.store.source_states()
        started: list[str] = []
        for source in sources or list(config.SOURCES):
            if states.get(source, {}).get("last_result") != "needs_login":
                continue
            if self._renew(source, "bootstrap"):
                started.append(source)
        return started

    # ------------------------------------------------------------- 触发
    async def run(self, sources: list[str] | None = None, force: bool = False) -> dict:
        requested = [s for s in (sources or list(config.SOURCES)) if s in self.adapters]
        accepted: list[str] = []
        skipped: list[dict] = []
        reference = now()

        states = self.store.source_states()
        tasks = []
        for source in requested:
            state = states.get(source, {})
            if self._locks[source].locked():
                skipped.append({"id": source, "reason": "running"})
                continue
            # 后台采集跳过 needs_login，避免用失效会话反复打外部站点；
            # 但用户显式点「刷新」时（force=True）必须真的重试一次——否则按钮点了
            # 没有任何请求发出，界面停在「需登录」且无路可走（ISS-DS-123）。
            if state.get("last_result") == "needs_login" and not force:
                # 存了凭据就在后台重登一次；成功后会自行触发该源采集（ISS-DS-124）
                self._renew(source, "background")
                skipped.append({"id": source, "reason": "needs_login"})
                continue
            if not force and policy.within_min_interval(
                state.get("last_attempt_at"), self.cfg.min_interval(source), reference
            ):
                skipped.append({"id": source, "reason": "min_interval"})
                continue
            accepted.append(source)
            tasks.append(asyncio.create_task(self._collect(source)))

        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for source, outcome in zip(accepted, results):
                if isinstance(outcome, BaseException):
                    # 单源异常不得影响其它源，但必须留痕，否则状态会静默停在 never
                    logger.error(
                        "采集任务异常 source=%s error=%s detail=%s",
                        source,
                        type(outcome).__name__,
                        str(outcome)[:200],
                    )
        return {"accepted": accepted, "skipped": skipped}

    async def abort(self) -> None:
        """停止在途采集：清除前调用，保证清空后不会被写回（REQ-009）。"""
        self._epoch += 1
        pending = list(self._tasks)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._tasks.clear()

    def _stale(self, epoch: int) -> bool:
        return epoch != self._epoch

    async def _collect(self, source: str) -> None:
        epoch = self._epoch
        async with self._locks[source]:
            if self._stale(epoch):
                return
            # sqlite3 是同步阻塞调用，座位快照接近 1MB，直接在主线程写会阻塞事件循环
            # 数百毫秒、拖慢并发的 /bootstrap（ISS-DS-113），统一放到线程里执行
            await asyncio.to_thread(self.store.set_running, source, True)
            session = self.vault.session(source) or {}
            adapter = self.adapters[source]
            try:
                result = await asyncio.wait_for(
                    adapter.fetch(session), timeout=self.cfg.timeout(source)
                )
            except asyncio.TimeoutError:
                if self._stale(epoch):
                    return
                await asyncio.to_thread(
                    self.store.set_source_result,
                    source,
                    "failed",
                    iso(now()),
                    f"采集超时（{int(self.cfg.timeout(source))} 秒）",
                )
                return
            except Exception as exc:  # 适配器异常不得影响其它源
                logger.warning("采集异常 source=%s error=%s", source, type(exc).__name__)
                if self._stale(epoch):
                    return
                await asyncio.to_thread(
                    self.store.set_source_result,
                    source,
                    "failed",
                    iso(now()),
                    f"采集异常（{type(exc).__name__}）",
                )
                return

            if self._stale(epoch):
                logger.info("采集结果已过期（清除后丢弃） source=%s", source)
                return

            captured = iso(now())
            if result.status in ("ok", "partial") and result.data is not None:
                await asyncio.to_thread(
                    self.store.put_snapshot, source, captured, result.status, result.data
                )
                if result.error:
                    await asyncio.to_thread(
                        self.store.set_source_result, source, result.status, captured, result.error
                    )
                self.vault.mark_source(source, True)
            else:
                # 失败不覆盖快照；只更新状态与原因
                await asyncio.to_thread(
                    self.store.set_source_result,
                    source,
                    result.status,
                    captured,
                    result.error or None,
                )
                if result.status in ("needs_login", "captcha"):
                    self.vault.mark_source(source, False)
                    # 会话真的过期了才重登；captcha 属人工介入，不自动重试
                    if result.status == "needs_login":
                        self._renew(source, "collect")

    def trigger(self, sources: list[str] | None = None) -> None:
        """后台采集，不阻塞当前请求（接口设计 §5.3）。"""
        task = asyncio.create_task(self.run(sources))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def trigger_force(self, sources: list[str] | None = None) -> None:
        """会话刚刷新后的强制重采（ISS-DS-124）。

        `trigger()` 会跳过 `needs_login` 的源——那正是刚换了会话的源，必须用 `force`
        才会真的重新请求；否则续期成功了，界面还停在「需登录」等下一次手动刷新。
        """
        task = asyncio.create_task(self.run(sources, force=True))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def refresh_if_stale(self, sources: list[str] | None = None) -> None:
        reference = now()
        states = self.store.source_states()
        stale = []
        for source in sources or list(config.SOURCES):
            # 用快照元信息判断新鲜度：座位快照接近 1MB，反序列化会阻塞事件循环
            snapshot = self.store.snapshot_meta(source)
            captured = snapshot["captured_at"] if snapshot else None
            state = policy.derive_state(
                states.get(source, {}).get("last_result"), captured, reference, self.cfg.freshness(source)
            )
            if state in ("stale", "never") and states.get(source, {}).get("last_result") != "needs_login":
                stale.append(source)
        if stale:
            self.trigger(stale)

    # ------------------------------------------------------------- 状态
    def source_statuses(self) -> list[dict]:
        reference = now()
        states = self.store.source_states()
        result = []
        for source in config.SOURCES:
            state = states.get(source, {})
            # 只要 captured_at：座位快照接近 1MB，取整份载荷会把每次 /bootstrap
            # 拖到数百毫秒（ISS-DS-113），这里统一只读元信息
            snapshot = self.store.snapshot_meta(source)
            captured = snapshot["captured_at"] if snapshot else None
            derived = policy.derive_state(
                state.get("last_result"), captured, reference, self.cfg.freshness(source)
            )
            result.append(
                {
                    "id": source,
                    "state": derived,
                    "running": bool(state.get("running")),
                    "capturedAt": captured,
                    "lastAttemptAt": state.get("last_attempt_at"),
                    "message": state.get("message"),
                }
            )
        return result

    def status_info(self) -> dict:
        # 演示模式没有真实会话：不显示需登录，也不允许走登录流程（REQ-010）
        if self.cfg.demo:
            session = {"state": "active", "account": None, "authenticatedAt": None}
        else:
            session = {
                "state": self.vault.session_state(config.SOURCES),
                "account": self.vault.account(),
                "authenticatedAt": self.vault.authenticated_at(),
            }
        # 续期状态随 status 一起下发，前端据此显示「正在自动登录」而不是干等
        session["renewal"] = self.renewal.status() if self.renewal is not None else None
        return {
            "mode": self.cfg.mode,
            "serverTime": iso(now()),
            "session": session,
            "sources": self.source_statuses(),
        }
