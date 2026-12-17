"""认证：口令登录换取 token（头部 X-Auth-Token + cookie 双通道）。"""

from __future__ import annotations

from fastapi import APIRouter, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .. import settings

router = APIRouter(prefix="/api/auth", tags=["auth"])

COOKIE_NAME = "aiwb_token"
COOKIE_MAX_AGE = 30 * 24 * 3600


class LoginIn(BaseModel):
    password: str


def set_auth_cookie(response: Response) -> None:
    """下发图片预览用的 cookie（<img> 等无法带自定义头的同源请求靠它过门禁）。"""
    response.set_cookie(
        COOKIE_NAME, settings.get_config()["access_token"], max_age=COOKIE_MAX_AGE, httponly=True, samesite="lax"
    )


@router.get("/status")
async def status() -> dict:
    """前端启动时探测：是否需要登录、运行模式。"""
    return {
        "need_auth": bool(settings.get_config()["access_token"]),
    }


@router.post("/login")
async def login(body: LoginIn, response: Response) -> dict:
    token = settings.get_config()["access_token"]
    if not token:
        return {"ok": True, "token": "", "message": "未启用口令，无需登录"}
    if body.password != token:
        return JSONResponse({"detail": "口令错误"}, status_code=401)
    set_auth_cookie(response)
    return {"ok": True, "token": token}


@router.post("/refresh")
async def refresh(response: Response) -> dict:
    """用请求头里的 token 换新 cookie（图片加载失败时前端自愈用）。

    本路径不豁免门禁，能走到这里说明中间件已校验过请求头或 cookie。
    """
    set_auth_cookie(response)
    return {"ok": True}


@router.post("/logout")
async def logout(response: Response) -> dict:
    """退出登录：清 cookie（localStorage 里的 token 由前端自己清）。

    不设门禁——口令改过之后也要能把浏览器里的旧 cookie 清掉。
    """
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}
