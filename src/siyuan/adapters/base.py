"""适配器基类与只读白名单客户端（接口设计 §5，NFR-06 / REQ-007）。

白名单 = 主机 + 方法 + 路径正则，由本模块强制；不在白名单的请求直接抛错并记日志。
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Literal, Protocol

import httpx

from ..domain.clock import iso, now

logger = logging.getLogger("siyuan.adapters")

SourceId = Literal["lms", "library", "timetable"]
SourceStatus = Literal["ok", "partial", "failed", "needs_login", "captcha"]

# 2026-11-01 实测：统一身份认证已迁至 identity1.xjtu.edu.cn（Keycloak + CAS 协议），
# ehall 走 /amp-auth-adapter/login；原 login/cas.xjtu.edu.cn 保留兼容。
CAS_HOST_LABELS = ("login", "cas", "sso", "auth")
CAS_HOST_PREFIXES = ("identity",)
CAS_PATH_MARKERS = ("auth/realms", "protocol/cas/login", "amp-auth-adapter", "/cas/login")
LOGIN_PAGE_MARKERS = ("统一身份认证", "统一认证", "userNameLogin", "authserver", "amp-auth-adapter")
CAS_HOST_MARKERS = ("login.xjtu.edu.cn", "cas.xjtu.edu.cn")


@dataclass(frozen=True, slots=True)
class AllowRule:
    host: str
    methods: tuple[str, ...]
    path_pattern: str
    purpose: str

    def matches(self, method: str, url: str) -> bool:
        parsed = httpx.URL(url)
        if parsed.host != self.host:
            return False
        if method.upper() not in self.methods:
            return False
        return re.fullmatch(self.path_pattern, parsed.path) is not None


# 接口设计 §5 白名单；CAS 登录页只由 Playwright 浏览器访问，不在 HTTP 客户端内
ALLOWLIST: tuple[AllowRule, ...] = (
    AllowRule("lms.xjtu.edu.cn", ("GET",), r"/api/todos", "学堂待办"),
    AllowRule("lms.xjtu.edu.cn", ("GET",), r"/api/current-semester-info", "学堂当前学期"),
    AllowRule("lms.xjtu.edu.cn", ("POST",), r"/api/my-courses", "学堂在读课程查询"),
    # 课程完成度（REQ-015，V11-OBS-02）：三条都是 2026-11-03 在实际页面观察到的
    # 只读 GET，路径段只允许数字，禁止通配与写方法（页面会发出的 activities-read
    # 属写操作，不在此列）。语义与证据见 核对记录/V11-OBS-01-契约核查.md 与
    # 核对记录/V11-OBS-02-接入说明.md。
    AllowRule(
        "lms.xjtu.edu.cn",
        ("GET",),
        r"/api/course/\d+/activity-reads-for-user",
        "本人身份（响应内 created_for_id 与本人 ID 相等）",
    ),
    AllowRule(
        "lms.xjtu.edu.cn",
        ("GET",),
        r"/api/course/\d+/homework-scores",
        "课程作业清单（homework_activities）",
    ),
    AllowRule(
        "lms.xjtu.edu.cn",
        ("GET",),
        r"/api/course/\d+/homework-student-status",
        "课程作业提交状态（作业→学生→状态）",
    ),
    AllowRule(
        "webvpn.xjtu.edu.cn",
        ("GET",),
        # 2026-11-01 实测：座位系统经 WebVPN 代理为 /http-8086/<enc>/，旧文档写的 /https/ 保留兼容
        r"/(?:https|http-\d+)/.*/(?:qspace|qseat)",
        "图书馆座位区域与座位状态",
    ),
    AllowRule(
        "ehall.xjtu.edu.cn",
        ("GET",),
        r"/portal/html/select_role\.html",
        "进入我的课表应用",
    ),
    AllowRule(
        "ehall.xjtu.edu.cn",
        ("POST",),
        r"/jwapp/sys/wdkb/modules/jshkcb/dqxnxq\.do",
        "当前学期代码",
    ),
    AllowRule(
        "ehall.xjtu.edu.cn",
        ("POST",),
        r"/jwapp/sys/wdkb/modules/xskcb/xskcb\.do",
        "本研课表",
    ),
    AllowRule(
        "ehall.xjtu.edu.cn",
        ("POST",),
        r"/jwapp/sys/wdkb/modules/jshkcb/cxjcs\.do",
        "校历",
    ),
)


class WhiteListViolation(RuntimeError):
    """请求不在只读白名单内。"""


@dataclass(slots=True)
class SourceResult:
    status: SourceStatus
    data: dict | None = None
    captured_at: str = field(default_factory=lambda: iso(now()))
    error: str | None = None

    @classmethod
    def ok(cls, data: dict) -> "SourceResult":
        return cls("ok", data)

    @classmethod
    def partial(cls, data: dict, error: str) -> "SourceResult":
        return cls("partial", data, error=error)

    @classmethod
    def failed(cls, error: str) -> "SourceResult":
        return cls("failed", None, error=error)

    @classmethod
    def needs_login(cls, error: str = "会话已失效") -> "SourceResult":
        return cls("needs_login", None, error=error)


class Adapter(Protocol):
    source: SourceId

    async def fetch(self, session: dict) -> SourceResult: ...


class ReadOnlyClient:
    """强制白名单的 httpx 客户端，带超时重试（接口设计 §5.2）。

    `async with` 会复用同一条连接池：逐请求新建客户端时，TLS 握手占了大头
    （实测 13 个课程级 GET：每请求新建 12 秒，共用连接 0.76 秒）。白名单仍是
    每次请求都校验，复用只影响连接，不影响放行范围。

    `deadline`（`time.monotonic()` 绝对时间）把「单次请求 + 重试退避」一起约束在
    调用方给的预算内：退避不再无条件睡满 1.5/2.25 秒，预算耗尽后不再发起新尝试。
    没有 deadline 时行为与原来完全一致（默认 None）。
    """

    RETRY_DELAYS = (1.5, 2.25)

    def __init__(self, cookies: dict | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self._cookies = cookies or {}
        self._transport = transport
        self._shared: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "ReadOnlyClient":
        self._shared = httpx.AsyncClient(
            cookies=self._cookies, follow_redirects=False, transport=self._transport
        )
        return self

    async def __aexit__(self, *_exc_info) -> None:
        if self._shared is not None:
            await self._shared.aclose()
            self._shared = None

    def _check(self, method: str, url: str) -> None:
        for rule in ALLOWLIST:
            if rule.matches(method, url):
                return
        logger.warning("白名单拒绝：%s %s", method, url)
        raise WhiteListViolation(f"{method} {url} 不在只读白名单内")

    async def _pause(self, attempt: int, deadline: float | None) -> None:
        """重试退避：有预算时把等待压到剩余时间内，没预算就不等了。"""
        delay = self.RETRY_DELAYS[attempt]
        if deadline is not None:
            delay = min(delay, deadline - time.monotonic())
            if delay <= 0:
                raise asyncio.TimeoutError("超出请求截止时间")
        await asyncio.sleep(delay)

    async def request(
        self,
        method: str,
        url: str,
        *,
        json_body: dict | None = None,
        form_body: dict | None = None,
        params: dict | None = None,
        headers: dict | None = None,
        timeout: float = 20.0,
        deadline: float | None = None,
    ) -> httpx.Response:
        self._check(method, url)
        attempts = 0
        last_error: Exception | None = None
        while attempts <= len(self.RETRY_DELAYS):
            attempt_timeout = timeout
            if deadline is not None:
                left = deadline - time.monotonic()
                if left <= 0:
                    # 预算到期：一次尝试都不再发起（不留悬空请求）
                    raise asyncio.TimeoutError("超出请求截止时间")
                attempt_timeout = max(0.001, min(timeout, left))
            try:
                if self._shared is not None:
                    response = await self._shared.request(
                        method, url, json=json_body, data=form_body, params=params,
                        headers=headers, timeout=attempt_timeout,
                    )
                else:
                    async with httpx.AsyncClient(
                        cookies=self._cookies,
                        follow_redirects=False,
                        timeout=attempt_timeout,
                        transport=self._transport,
                        headers=headers,
                    ) as client:
                        response = await client.request(
                            method, url, json=json_body, data=form_body, params=params
                        )
                if response.status_code >= 500 and attempts < len(self.RETRY_DELAYS):
                    last_error = httpx.HTTPStatusError(
                        "服务端错误", request=response.request, response=response
                    )
                    await self._pause(attempts, deadline)
                    attempts += 1
                    continue
                return response
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempts >= len(self.RETRY_DELAYS):
                    break
                await self._pause(attempts, deadline)
                attempts += 1
        raise last_error if last_error else RuntimeError("请求失败")

    async def get(self, url: str, **kwargs) -> httpx.Response:
        return await self.request("GET", url, **kwargs)

    async def post(self, url: str, **kwargs) -> httpx.Response:
        return await self.request("POST", url, **kwargs)


def _looks_like_login_redirect(location: str) -> bool:
    """判断 302 的 Location 是否指向登录页（统一认证 / WebVPN 两种形态）。

    2026-11-03 实测：WebVPN 会话过期后，座位系统把 `qspace` 302 到
    `https://webvpn.xjtu.edu.cn/login`。该地址既不含 CAS 路径标记，主机名也不是
    identity/cas，旧规则识别不出来，座位源被降级成「部分区域未读取」——界面上只看到
    空数据，没有任何「需要登录」的提示。因此补一条通用规则：重定向目标路径以
    `/login` 结尾即视为会话失效。
    """
    if not location:
        return False
    lowered = location.lower()
    if any(marker in lowered for marker in CAS_PATH_MARKERS):
        return True
    if httpx.URL(location).path.rstrip("/").lower().endswith("/login"):
        return True
    host = (httpx.URL(location).host or "").lower()
    if host.endswith("xjtu.edu.cn"):
        label = host.split(".")[0]
        if label in CAS_HOST_LABELS or label.startswith(CAS_HOST_PREFIXES):
            return True
    return any(marker in lowered for marker in CAS_HOST_MARKERS)


def is_login_page(response: httpx.Response) -> bool:
    """302 到 CAS / 401 / HTML 登录页特征 → 会话失效（接口设计 §5.2）。"""
    if response.status_code == 401:
        return True
    if response.is_redirect:
        if _looks_like_login_redirect(response.headers.get("location") or ""):
            return True
    if response.status_code == 403:
        return False
    content_type = (response.headers.get("content-type") or "").lower()
    if "text/html" in content_type:
        body = response.text[:4000]
        if any(marker in body for marker in LOGIN_PAGE_MARKERS):
            return True
        if any(marker in body for marker in CAS_HOST_MARKERS):
            return True
    return False


def classify(response: httpx.Response, expect_json: bool = True) -> SourceResult | None:
    """返回 None 表示可以继续解析；否则给出终止状态。"""
    if is_login_page(response):
        return SourceResult.needs_login("会话已失效，请重新登录")
    if response.status_code == 403:
        return SourceResult.failed("无权限（403）")
    if response.status_code >= 400:
        return SourceResult.failed(f"请求失败（{response.status_code}）")
    if expect_json:
        content_type = (response.headers.get("content-type") or "").lower()
        if "json" not in content_type:
            return SourceResult.failed("响应不是 JSON")
        try:
            response.json()
        except ValueError:
            return SourceResult.failed("响应无法解析为 JSON")
    return None
