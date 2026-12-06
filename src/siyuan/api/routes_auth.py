"""登录相关接口（接口设计 §3：登录只允许本机）。

自动续期凭据（ISS-DS-124）：用户明确同意把学号密码存在本机，换取会话过期后自动
重登。这里只负责保存 / 查看 / 删除，**任何响应都不回显密码**——`GET` 只给脱敏学号
与保存时间。清理由 `DELETE /settings/clear`（退出并清除）一并完成。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..access import guard
from ..api import errors
from ..vault.credentials import CredentialError

router = APIRouter()


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)
    # 登录成功且勾选时才落盘（默认勾选：用户诉求就是「别让我反复登录」）
    remember: bool = True


class CredentialBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


@router.post("/auth/login", status_code=202, dependencies=[Depends(guard.require_local)])
async def login(body: LoginBody, request: Request) -> JSONResponse:
    jobs = request.app.state.jobs
    remember = bool(body.remember) and not request.app.state.config.demo
    payload = jobs.start(body.username, body.password, manual=False, remember=remember)
    # 不保留密码：请求对象随响应释放，任务内也只存在于调用栈
    body.password = ""
    return JSONResponse(status_code=202, content=payload)


@router.post("/auth/manual", status_code=202, dependencies=[Depends(guard.require_local)])
async def manual_login(request: Request) -> JSONResponse:
    jobs = request.app.state.jobs
    payload = jobs.start("", "", manual=True)
    return JSONResponse(status_code=202, content=payload)


@router.get("/auth/jobs/{job_id}", dependencies=[Depends(guard.require_local)])
async def login_job(job_id: str, request: Request) -> dict:
    try:
        return request.app.state.jobs.get(job_id)
    except errors.ApiError:
        raise


@router.get("/auth/credentials", dependencies=[Depends(guard.require_local)])
async def read_credentials(request: Request) -> dict:
    app = request.app.state
    body = app.credentials.info()
    body["renewal"] = app.renewal.status() if app.renewal is not None else None
    return body


@router.put("/auth/credentials", dependencies=[Depends(guard.require_local)])
async def write_credentials(body: CredentialBody, request: Request) -> dict:
    """手动保存凭据（设置页用）；登录页的「记住本机」走 `POST /auth/login`。"""
    app = request.app.state
    if app.config.demo:
        raise errors.conflict("DEMO_MODE", "演示模式不保存凭据")
    try:
        info = app.credentials.save(body.username, body.password)
    except CredentialError as exc:
        raise errors.conflict("CREDENTIAL_UNAVAILABLE", str(exc)) from exc
    finally:
        body.password = ""
    return info


@router.delete(
    "/auth/credentials",
    status_code=204,
    dependencies=[Depends(guard.require_local)],
)
async def delete_credentials(request: Request) -> Response:
    """删除本机保存的学号密码（幂等）；已有会话不受影响。"""
    request.app.state.credentials.clear()
    return Response(status_code=204)


@router.post("/auth/renew", status_code=202, dependencies=[Depends(guard.require_local)])
async def renew_now(request: Request) -> JSONResponse:
    """手动触发一次自动续期（设置页/座位页「立即重登」）。"""
    app = request.app.state
    if app.renewal is None:
        raise errors.conflict("RENEW_UNAVAILABLE", "自动续期不可用")
    started = app.renewal.request("library", "manual")
    return JSONResponse(
        status_code=202, content={"started": started, "renewal": app.renewal.status()}
    )
