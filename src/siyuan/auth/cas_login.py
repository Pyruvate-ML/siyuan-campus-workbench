"""统一认证登录任务（REQ-001 / REQ-008，总体设计 §5.1）。

密码只在本任务的调用栈内存在：交给驱动后立即丢弃，不写库、不写日志、不进任务对象。
真实 CAS 登录由 Playwright 驱动完成，登录页结构需先用本人账号做探针（ISS-107）。
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import time
from dataclasses import dataclass, field
from typing import Protocol

from ..api import errors
from ..domain.clock import iso, now

logger = logging.getLogger("siyuan.auth")

JOB_TTL_SECONDS = 120


@dataclass(slots=True)
class LoginOutcome:
    state: str  # succeeded | failed | captcha
    step: str  # cas | lms | library | timetable | done
    sessions: dict[str, dict] = field(default_factory=dict)
    sources: list[dict] = field(default_factory=list)
    message: str | None = None
    account: str | None = None


class LoginDriver(Protocol):
    async def login(self, username: str, password: str, manual: bool) -> LoginOutcome: ...


class LoginUnavailable(RuntimeError):
    """登录通道未就绪（未安装浏览器运行库 / 未完成登录探针）。"""


class LoginFailed(RuntimeError):
    """账号或密码错误、页面结构变化等确定性失败。"""


class CaptchaRequired(RuntimeError):
    """需要人工完成验证（验证码 / 二次验证）。"""


LMS_URL = "https://lms.xjtu.edu.cn/"
EHALL_URL = "https://ehall.xjtu.edu.cn/"
WEBVPN_URL = "https://webvpn.xjtu.edu.cn/"
TIMETABLE_APP_ID = "4770397878132218"

PLACEHOLDER_ACCOUNT = 'input[placeholder="请输入职工号/学号/手机号"]'
PLACEHOLDER_PASSWORD = 'input[placeholder="请输入登录密码"]'
LOGIN_BUTTON = "button.login-btn:visible"
TAB_ACCOUNT = "账号密码登录"

# 页面出现这些文本说明需要人工介入，不能当作密码错误重试
CAPTCHA_WORDS = ("验证码", "滑块", "动态密码", "二次验证", "手机验证")
PASSWORD_WORDS = ("用户名或密码错误", "密码错误", "账号或密码", "账户不存在", "已锁定")

_SEAT_BASE_RE = re.compile(r"(/(?:https|http-\d+)/[^/]+/)")


def cookies_for(cookies: list[dict], host: str) -> dict[str, str]:
    """按主机挑出可用的 Cookie（含父域 Cookie）。"""
    picked: dict[str, str] = {}
    for cookie in cookies:
        domain = (cookie.get("domain") or "").lstrip(".").lower()
        if host == domain or host.endswith("." + domain):
            picked[cookie["name"]] = cookie["value"]
    return picked


def seat_base_from(url: str) -> str | None:
    """从 WebVPN 座位页地址提取 `/http-8086/<enc>/` 形式的基础地址。"""
    match = _SEAT_BASE_RE.search(url or "")
    if not match:
        return None
    return f"https://webvpn.xjtu.edu.cn{match.group(1)}"


class PlaywrightCasDriver:
    """真实登录驱动：统一身份认证（账号密码）→ 学堂 / 综合服务平台 / WebVPN。

    结构由 2026-11-01 本人账号探针确认（ISS-DS-105）：
    - 登录页 `login.xjtu.edu.cn/cas/login`，Element UI 表单，默认在「手机动态密码」标签，
      需切到「账号密码登录」再提交；
    - 综合服务平台需先过 `amp-auth-adapter`，再在 `select_role.html` 选身份（学生）；
    - 图书馆座位系统在 WebVPN 内（`rg.lib.xjtu.edu.cn:8086`），需在 WebVPN 内再次登录。

    密码只在本方法调用栈内出现，结束后立即丢弃；不写库、不写日志、不进任务对象。
    """

    def __init__(self, headless: bool = True, timeout: float = 60.0):
        self.headless = headless
        self.timeout = timeout

    # ------------------------------------------------------------------ 入口
    async def login(self, username: str, password: str, manual: bool) -> LoginOutcome:
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:  # pragma: no cover - 依赖缺失时给出可执行提示
            raise LoginUnavailable("未安装 Playwright，请先安装运行库") from exc

        browser = None
        try:
            async with async_playwright() as pw:
                browser = await self._launch(pw)
                context = await browser.new_context(locale="zh-CN")
                page = await context.new_page()
                sources: list[dict] = []

                await self._login_cas(page, username, password, manual)
                sources.append({"id": "lms", "state": "ok"})

                timetable_state, timetable_message = await self._enter_timetable(page)
                sources.append(
                    {"id": "timetable", "state": timetable_state, "message": timetable_message}
                )

                library_state, library_message, seat_base, floors = await self._enter_library(
                    page, username, password, manual
                )
                sources.append(
                    {"id": "library", "state": library_state, "message": library_message}
                )

                raw = await context.cookies()
                sessions: dict[str, dict] = {}
                lms_cookies = cookies_for(raw, "lms.xjtu.edu.cn")
                if lms_cookies:
                    sessions["lms"] = {"cookies": lms_cookies}
                ehall_cookies = cookies_for(raw, "ehall.xjtu.edu.cn")
                if timetable_state == "ok" and ehall_cookies:
                    sessions["timetable"] = {"cookies": ehall_cookies}
                webvpn_cookies = cookies_for(raw, "webvpn.xjtu.edu.cn")
                if library_state == "ok" and webvpn_cookies and seat_base:
                    sessions["library"] = {
                        "cookies": webvpn_cookies,
                        "seat_base": seat_base,
                        "floors": floors,
                        "name": "图书馆",
                    }

                state = "succeeded" if len(sessions) == 3 else "failed"
                message = None
                if state == "failed":
                    missing = [s for s in ("lms", "library", "timetable") if s not in sessions]
                    message = "以下来源未能建立会话：" + "、".join(missing)
                return LoginOutcome(
                    state=state,
                    step="done",
                    sessions=sessions,
                    sources=sources,
                    message=message,
                    account=username,
                )
        finally:
            password = ""  # noqa: F841 - 立即丢弃
            if browser is not None:
                try:
                    await browser.close()
                except Exception:  # pragma: no cover - 关闭失败不影响结果
                    pass

    async def _launch(self, pw):
        last: Exception | None = None
        for channel in ("chrome", "msedge", None):
            try:
                kwargs = {"headless": self.headless}
                if channel:
                    kwargs["channel"] = channel
                return await pw.chromium.launch(**kwargs)
            except Exception as exc:  # 依次尝试本机已装浏览器
                last = exc
        raise LoginUnavailable(f"未找到可用浏览器：{last}")

    # ------------------------------------------------------------------ 步骤
    async def _fill_login(self, page, username: str, password: str) -> None:
        await page.get_by_text(TAB_ACCOUNT, exact=True).click(timeout=15000)
        await page.wait_for_timeout(500)
        await page.fill(PLACEHOLDER_ACCOUNT, username)
        await page.fill(PLACEHOLDER_PASSWORD, password)
        await page.locator(LOGIN_BUTTON).click(timeout=15000)

    async def _settle(self, page, success_marker: str, seconds: int = 60) -> str:
        """等待登录结果：返回 ok / captcha / failed。"""
        for _ in range(seconds):
            url = page.url
            if success_marker in url:
                return "ok"
            try:
                text = await page.evaluate("() => document.body.innerText.slice(0, 2000)")
            except Exception:
                # 正在跳转导致执行上下文销毁，下一轮再看
                await page.wait_for_timeout(1000)
                continue
            if any(word in text for word in CAPTCHA_WORDS):
                return "captcha"
            if any(word in text for word in PASSWORD_WORDS):
                return "failed"
            await page.wait_for_timeout(1000)
        return "failed"

    async def _login_cas(self, page, username: str, password: str, manual: bool) -> None:
        await page.goto(LMS_URL, wait_until="domcontentloaded", timeout=self.timeout * 1000)
        await page.wait_for_timeout(2000)
        if "/user/" in page.url:
            return  # 已有会话
        try:
            await self._fill_login(page, username, password)
        except Exception as exc:
            raise LoginFailed(f"登录页结构变化：{type(exc).__name__}") from exc

        result = await self._settle(page, "/user/")
        if result == "ok":
            return
        if result == "captcha":
            raise CaptchaRequired("需要人工完成验证")
        if manual:
            # 手动模式：留出时间让用户在弹出的浏览器里完成验证
            for _ in range(120):
                if "/user/" in page.url:
                    return
                await page.wait_for_timeout(1000)
        raise LoginFailed("登录未通过，请检查学号与密码")

    async def _enter_timetable(self, page) -> tuple[str, str | None]:
        try:
            await page.goto(
                f"{EHALL_URL}amp-auth-adapter/login?service={EHALL_URL}",
                wait_until="domcontentloaded",
                timeout=self.timeout * 1000,
            )
            await page.wait_for_timeout(2500)
            await page.goto(
                f"{EHALL_URL}portal/html/select_role.html?appId={TIMETABLE_APP_ID}",
                wait_until="domcontentloaded",
                timeout=self.timeout * 1000,
            )
            await page.wait_for_timeout(2000)
            await page.get_by_text("学生", exact=True).first.click(timeout=15000)
            await page.wait_for_timeout(6000)
        except Exception as exc:
            return "failed", f"综合服务平台入口失败：{type(exc).__name__}"
        if "/jwapp/" not in page.url:
            return "failed", "未能进入本研课表应用"
        return "ok", None

    async def _enter_library(
        self, page, username: str, password: str, manual: bool
    ) -> tuple[str, str | None, str | None, list[dict]]:
        try:
            await page.goto(
                f"{WEBVPN_URL}login?cas_login=true",
                wait_until="domcontentloaded",
                timeout=self.timeout * 1000,
            )
            await page.wait_for_timeout(4000)
            if "cas/login" in page.url:
                await self._fill_login(page, username, password)
                await page.wait_for_timeout(8000)
                if "cas/login" in page.url:
                    return "failed", "WebVPN 登录未完成", None, []

            await page.goto(WEBVPN_URL, wait_until="domcontentloaded", timeout=self.timeout * 1000)
            await page.wait_for_timeout(2000)

            # 门户里的「预约座位」以新标签页打开，不能直接 await click 的导航
            seat_page = page
            try:
                async with page.context.expect_page(timeout=15000) as info:
                    await page.get_by_role("link", name="预约座位").first.click(timeout=15000)
                seat_page = await info.value
            except Exception:
                seat_page = page
            await seat_page.wait_for_timeout(3000)

            if not _SEAT_BASE_RE.search(seat_page.url):
                seat_page = next(
                    (item for item in page.context.pages if _SEAT_BASE_RE.search(item.url)),
                    seat_page,
                )
            if not _SEAT_BASE_RE.search(seat_page.url):
                return "failed", "座位系统入口失败", None, []

            # 座位系统是登录后才可访问的二级页面，需要再点一次导航
            try:
                await seat_page.get_by_role("link", name="座位预约").first.click(timeout=15000)
                await seat_page.wait_for_timeout(4000)
            except Exception:
                pass

            seat_base = seat_base_from(seat_page.url)
            if not seat_base:
                return "failed", "座位系统地址无法解析", None, []

            floors = await self._read_floors(seat_page)
            if not floors:
                return "failed", "座位系统楼层清单为空", seat_base, []
            return "ok", None, seat_base, floors
        except Exception as exc:
            return "failed", f"座位系统入口失败：{type(exc).__name__}", None, []

    async def _read_floors(self, seat_page) -> list[dict]:
        options = await seat_page.eval_on_selector_all(
            "select option",
            "els => els.map(e => ({id: e.value, text: String(e.innerText || '').trim()}))",
        )
        floors: list[dict] = []
        for option in options:
            floor_id = (option.get("id") or "").strip()
            if not floor_id:
                continue
            name = option["text"].split("(")[0].split("（")[0].strip() or floor_id
            floors.append({"id": floor_id, "name": name})
        return floors


class LoginJobs:
    def __init__(self, vault, collector, driver: LoginDriver | None = None, credentials=None):
        self.vault = vault
        self.collector = collector
        self.driver = driver or PlaywrightCasDriver()
        # 自动续期凭据（ISS-DS-124）：只有用户勾选「记住本机」时才在这里落盘，
        # 且必须等登录真的成功——否则会把打错的密码存下来，之后每次续期都失败。
        self.credentials = credentials
        self._jobs: dict[str, dict] = {}
        self._running: str | None = None

    # ------------------------------------------------------------- 查询
    def get(self, job_id: str) -> dict:
        job = self._jobs.get(job_id)
        if job is None or time.monotonic() - job["_created"] > JOB_TTL_SECONDS:
            self._jobs.pop(job_id, None)
            raise errors.not_found("登录任务不存在")
        return {key: value for key, value in job.items() if not key.startswith("_")}

    # ------------------------------------------------------------- 启动
    def start(self, username: str, password: str, manual: bool = False, remember: bool = False) -> dict:
        if self._running is not None:
            raise errors.ApiError(409, "LOGIN_IN_PROGRESS", "已有登录任务在运行")
        job_id = f"j_{secrets.token_hex(3)}"
        job = {
            "id": job_id,
            "state": "running",
            "step": "cas",
            "sources": [],
            "message": None,
            "_created": time.monotonic(),
        }
        self._jobs[job_id] = job
        self._running = job_id
        asyncio.create_task(self._run(job_id, username, password, manual, remember))
        return {"jobId": job_id}

    async def _run(
        self, job_id: str, username: str, password: str, manual: bool, remember: bool = False
    ) -> None:
        job = self._jobs[job_id]
        await self._execute(job, username, password, manual, remember)
        self._running = None

    async def run_inline(self, username: str, password: str, remember: bool = False) -> dict:
        """自动续期专用：在当前协程内跑完一次登录，不新建对外可见的 job。

        与 `start` 共用互斥与执行体，因此自动续期和用户手动登录不会同时驱动浏览器；
        调用方 `await` 到结果后自行决定后续动作（`AutoRenewer` 用返回值判断成败）。
        """
        if self._running is not None:
            raise errors.ApiError(409, "LOGIN_IN_PROGRESS", "已有登录任务在运行")
        job_id = f"j_{secrets.token_hex(3)}"
        job = {
            "id": job_id,
            "state": "running",
            "step": "cas",
            "sources": [],
            "message": None,
            "_created": time.monotonic(),
        }
        self._jobs[job_id] = job
        self._running = job_id
        try:
            await self._execute(job, username, password, False, remember)
        finally:
            self._running = None
        return {key: value for key, value in job.items() if not key.startswith("_")}

    async def _execute(
        self, job: dict, username: str, password: str, manual: bool, remember: bool = False
    ) -> None:
        try:
            outcome = await self.driver.login(username, password, manual)
            if outcome.state == "succeeded" and remember and self.credentials is not None:
                # 只在登录成功后落盘；保存失败不影响本次登录结果
                try:
                    self.credentials.save(outcome.account or username, password)
                except Exception as exc:
                    logger.warning("自动续期凭据保存失败：%s", type(exc).__name__)
        except LoginUnavailable as exc:
            job.update({"state": "failed", "step": "cas", "message": str(exc)})
            return
        except Exception as exc:  # 不泄露内部细节
            logger.warning("登录任务异常：%s", type(exc).__name__)
            job.update({"state": "failed", "step": "cas", "message": "登录失败，请稍后重试"})
            return
        finally:
            password = ""  # noqa: F841 - 立即丢弃，不落盘不写日志

        job["state"] = outcome.state
        job["step"] = outcome.step
        job["sources"] = outcome.sources
        job["message"] = outcome.message
        # 拿到多少会话就写多少：整体 state 为 failed 只代表「有源没建起来」，
        # 把已经成功的会话一起丢掉会让那些源白白继续过期（ISS-DS-124 实测：
        # 课表应用入口失败时，座位本来已经拿到了，却被整份丢弃）。
        if outcome.sessions:
            self.vault.set_sessions(outcome.sessions, outcome.account)
            self.collector.trigger()
        elif outcome.state == "captcha":
            job["message"] = outcome.message or "需要人工完成验证"

    # 测试与手动模式使用：直接注入结果
    def install_job(self, job_id: str, **fields) -> None:
        job = {
            "id": job_id,
            "state": fields.get("state", "succeeded"),
            "step": fields.get("step", "done"),
            "sources": fields.get("sources", []),
            "message": fields.get("message"),
            "_created": time.monotonic(),
        }
        self._jobs[job_id] = job

    def collected_at(self) -> str:
        return iso(now())
