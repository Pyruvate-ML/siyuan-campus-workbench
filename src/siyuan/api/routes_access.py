"""访问控制与配对接口（REQ-002）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from ..access import guard, pairing
from ..api import errors

router = APIRouter()


class PairBody(BaseModel):
    code: str = Field(min_length=1, max_length=12)
    deviceName: str = Field(min_length=1, max_length=40)


@router.post("/access/pairing-codes", status_code=201, dependencies=[Depends(guard.require_local)])
async def create_pairing_code(request: Request) -> JSONResponse:
    payload = pairing.create_code(request.app.state.store)
    return JSONResponse(status_code=201, content=payload)


@router.post("/access/pair", status_code=201)
async def pair(body: PairBody, request: Request) -> JSONResponse:
    guard.check_host(request)
    guard.check_origin(request)
    store = request.app.state.store
    payload = pairing.redeem(store, body.code.strip(), body.deviceName.strip())
    return JSONResponse(status_code=201, content=payload)


@router.get("/access/devices", dependencies=[Depends(guard.require_local)])
async def list_devices(request: Request) -> list[dict]:
    return request.app.state.store.devices()


@router.delete("/access/devices/{device_id}", status_code=204, dependencies=[Depends(guard.require_local)])
async def revoke_device(device_id: str, request: Request) -> Response:
    from ..domain.clock import iso, now

    if not request.app.state.store.revoke_device(device_id, iso(now())):
        raise errors.not_found("设备不存在")
    return Response(status_code=204)
