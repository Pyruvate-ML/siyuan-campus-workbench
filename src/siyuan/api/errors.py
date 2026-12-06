"""统一错误包络（接口设计 §1 / §3.1）。

响应体只有 `{"error": {"code", "message"}}`，不含堆栈、Cookie、密码。
`VALIDATION` 可附 `fields: [{"path", "message"}]` 定位到具体字段（接口设计 v0.2）。
"""

from __future__ import annotations

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, fields: list[dict] | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.fields = fields or None


def envelope(code: str, message: str, fields: list[dict] | None = None) -> dict:
    body: dict = {"error": {"code": code, "message": message}}
    if fields:
        body["error"]["fields"] = fields
    return body


# 常用错误（code 与 HTTP 状态一一对应，见接口设计 §3.1）
def unauthorized(message: str = "设备未配对") -> ApiError:
    return ApiError(401, "UNAUTHORIZED", message)


def local_only(message: str = "请在电脑上登录") -> ApiError:
    return ApiError(403, "LOCAL_ONLY", message)


def bad_origin() -> ApiError:
    return ApiError(403, "BAD_ORIGIN", "请求来源不受信任")


def bad_host() -> ApiError:
    return ApiError(421, "BAD_HOST", "主机名不受信任")


def not_found(message: str = "不存在") -> ApiError:
    return ApiError(404, "NOT_FOUND", message)


def validation(message: str = "请求参数不正确", fields: list[dict] | None = None) -> ApiError:
    return ApiError(422, "VALIDATION", message, fields)


def conflict(code: str, message: str) -> ApiError:
    """409：学期状态与请求冲突（SEMESTER_UNKNOWN / MISMATCH / FROM_CALENDAR）。"""
    return ApiError(409, code, message)


async def api_error_handler(_request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status, content=envelope(exc.code, exc.message, exc.fields)
    )


async def validation_error_handler(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    detail = "请求参数不正确"
    errors = exc.errors()
    if errors:
        location = ".".join(str(part) for part in errors[0].get("loc", []) if part != "body")
        detail = f"{location or '请求体'}：{errors[0].get('msg', detail)}"
    return JSONResponse(status_code=422, content=envelope("VALIDATION", detail))
