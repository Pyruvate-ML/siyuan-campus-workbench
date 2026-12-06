"""会话过期后的自动重新登录（ISS-DS-124，用户显式授权）。

问题（ISS-DS-123 遗留）：座位数据走 WebVPN，WebVPN 票比学堂会话先失效；票过期后
WebVPN 把请求 302 回登录页，用户点「重新登录」还得再输一次密码。用户明确要求
「不需要重复登录，随时刷新都能用」，因此把账号密码保存在本机（DPAPI，见
`vault/credentials.py`），在检测到 `needs_login` 时后台重登一次。

克制是这里的设计重点——自动重登会真的提交密码，做错方向会触发风控或锁定账号：

- **只在明确过期时触发**：由 `needs_login` 驱动，不按时间无脑轮询；
- **串行**：同一时刻只跑一次，且与用户手动登录共用 `LoginJobs` 互斥；
- **冷却**：成功后再等 `COOLDOWN_SECONDS`；失败按 5/10/20 分钟退避，最长 1 小时；
- **遇到验证码立刻停手**：`captcha` 是要求人工介入的终态，不重试只留提示；
- **不改采集口径**：续期成功后由采集器按正常流程重新拉数据，续期本身不写快照。
"""

from __future__ import annotations

import asyncio
import logging
import time

from ..domain.clock import iso, now

logger = logging.getLogger("siyuan.auth")

# 成功后再等 `COOLDOWN_SECONDS`；部分源长期建不起来（实测课表应用入口失败）时用更长
# 的冷却，避免每进一次页面就驱动一次浏览器登录
COOLDOWN_SECONDS = 90.0
PARTIAL_COOLDOWN_SECONDS = 1800.0
# 失败退避：5 分钟起，逐次翻倍，封顶 1 小时（密码错/被风控时不要越试越勤）
FAIL_BACKOFF_BASE = 300.0
FAIL_BACKOFF_MAX = 3600.0
# 一次登录覆盖的会话范围：用来判断「哪几个源这次没建起来」
RENEWABLE = ("lms", "library", "timetable")


class AutoRenewer:
    def __init__(self, credentials, jobs, collector, cfg, clock=None, monotonic=None):
        self.credentials = credentials
        self.jobs = jobs
        self.collector = collector
        self.cfg = cfg
        self._clock = clock or now
        self._monotonic = monotonic or time.monotonic
        self._task: asyncio.Task | None = None
        self._state = "idle"
        self._source: str | None = None
        self._message: str | None = None
        self._started_at: str | None = None
        self._finished_at: str | None = None
        self._failures = 0
        self._next_allowed = 0.0
        # 上次续期里没建起来的源：自动触发（进页面/后台）不再重试，只有手动才放行，
        # 否则一个长期不可用的源会让应用反复驱动浏览器登录
        self._blocked: set[str] = set()

    # ------------------------------------------------------------- 查询
    @property
    def enabled(self) -> bool:
        """演示模式没有真实会话，不该用凭据去打外部站点（REQ-010）。"""
        return not self.cfg.demo

    def status(self) -> dict:
        remaining = max(0, int(round(self._next_allowed - self._monotonic())))
        return {
            "enabled": self.enabled,
            "state": self._state,
            "source": self._source,
            "message": self._message,
            "startedAt": self._started_at,
            "finishedAt": self._finished_at,
            "failures": self._failures,
            "retryAfterSeconds": remaining if self._state in ("failed", "partial") else 0,
            "blockedSources": sorted(self._blocked),
            "credential": self.credentials.info(),
        }

    # ------------------------------------------------------------- 触发
    def request(self, source: str, reason: str = "needs_login") -> bool:
        """尝试启动一次自动续期；返回是否真的启动（False 时调用方无需等待）。"""
        if not self.enabled:
            return False
        if self._task is not None and not self._task.done():
            return False
        if not self.credentials.has():
            return False
        if reason == "manual":
            # 手动「立即重登」是用户明确要求：解除封堵，也跳过冷却
            self._blocked.discard(source)
        elif source in self._blocked:
            return False
        if reason != "manual" and self._monotonic() < self._next_allowed:
            return False
        logger.info("自动续期启动 source=%s reason=%s", source, reason)
        # 状态在发起处就切到 running：create_task 只是排队，协程要等事件循环让出才跑，
        # 若等 _run 里再改状态，紧接着生成的响应会显示 idle，前端就不会开始跟随轮询
        self._state = "running"
        self._source = source
        self._message = None
        self._started_at = iso(self._clock())
        self._task = asyncio.create_task(self._run(source))
        self._task.add_done_callback(self._clear)
        return True

    async def wait(self, timeout: float = 300.0) -> None:
        """等待当前续期结束（测试与收尾用）。"""
        task = self._task
        if task is None:
            return
        await asyncio.wait_for(asyncio.shield(task), timeout)

    def _clear(self, task: asyncio.Task) -> None:
        self._task = None

    # ------------------------------------------------------------- 执行
    async def _run(self, source: str) -> None:
        pair = self.credentials.pair()
        if pair is None:
            # 启动到执行之间凭据被删了（用户点了删除），直接回到空闲
            self._finish("idle", None)
            return
        account, secret = pair
        self._source = source
        self._started_at = self._started_at or iso(self._clock())
        try:
            job = await self.jobs.run_inline(account, secret, remember=False)
        except Exception as exc:  # 登录任务互斥（409）或驱动异常，都不该影响采集
            logger.warning("自动续期异常：%s", type(exc).__name__)
            self._failures += 1
            self._next_allowed = self._monotonic() + self._backoff()
            self._finish("failed", "自动登录失败")
            return
        finally:
            secret = ""  # noqa: F841 - 明文只活在这段调用栈里

        state = job.get("state")
        by_source = {
            item.get("id"): item.get("state") for item in (job.get("sources") or []) if item.get("id")
        }
        # succeeded 的含义就是三份会话都建好了，此时不必再逐源核对
        missing = [] if state == "succeeded" else [sid for sid in RENEWABLE if by_source.get(sid) != "ok"]
        # 目标源恢复了就算这次续期有用：整体 state 为 failed 通常只是别的源没建起来
        # （实测课表应用入口失败），不该因此判本次续期失败并让座位继续空着
        if state == "succeeded" or by_source.get(source) == "ok":
            self._failures = 0
            # 必须 force：刚换过会话的源此刻还标着 needs_login，非 force 的采集会跳过它
            self.collector.trigger_force()
            if missing:
                self._blocked = set(missing)
                self._next_allowed = self._monotonic() + PARTIAL_COOLDOWN_SECONDS
                self._finish("partial", "未恢复：" + "、".join(missing))
            else:
                self._blocked = set()
                self._next_allowed = self._monotonic() + COOLDOWN_SECONDS
                self._finish("succeeded", None)
            return

        self._failures += 1
        self._next_allowed = self._monotonic() + self._backoff()
        if state == "captcha":
            message = "需要人工验证，请手动登录一次"
        else:
            message = job.get("message") or "自动登录失败"
        logger.info("自动续期未成功 source=%s state=%s failures=%s", source, state, self._failures)
        self._finish("failed", message)

    def _backoff(self) -> float:
        step = max(0, self._failures - 1)
        return min(FAIL_BACKOFF_BASE * (2**step), FAIL_BACKOFF_MAX)

    def _finish(self, state: str, message: str | None) -> None:
        self._state = state
        self._message = message
        self._finished_at = iso(self._clock())
