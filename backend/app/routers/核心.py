from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.db import 连接
from app.modules import 析钉栈
from app.modules import 投毒冲刷 as 毒刷模块

api = APIRouter()


class 窗体(BaseModel):
    条数: int = Field(default=3, ge=1, le=8)
    名键: str = "svc.local"
    现在: float | None = None


class 冲刷窗体(BaseModel):
    区号: str = Field(..., min_length=1)
    名键: str = Field(default="P1", min_length=1)
    条号: str | None = None


class 撕条窗体(BaseModel):
    条号: str
    移除: bool = False


class 区号窗体(BaseModel):
    区号: str = Field(..., min_length=1)


class 播种窗体(BaseModel):
    夹具名: str | None = None


def _run(fn, *a, **kw):
    c = 连接()
    try:
        return fn(c, *a, **kw)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


def _冲刷run(fn, *a, **kw):
    c = 连接()
    try:
        return fn(c, *a, **kw)
    except 毒刷模块.冲刷错误 as e:
        raise HTTPException(400, {"错码": e.错码, "详情": str(e)}) from e
    finally:
        c.close()


@api.get("/api/健康")
def 健康():
    return {"ok": True, "名": "析钉"}


@api.get("/api/情概况")
def 情概况():
    return _run(析钉栈.情概况)


@api.get("/api/列表/{name}")
def 列表(name: str):
    return _run(析钉栈.列表, name)


@api.post("/api/清场归零")
def 清场归零():
    return _run(析钉栈.清场归零)


@api.post("/api/灌一撮问询")
def 灌一撮问询(body: 窗体):
    return _run(析钉栈.灌一撮问询, body.条数)


@api.post("/api/扫废到期")
def 扫废到期(body: 窗体):
    return _run(析钉栈.扫废到期, body.现在)


@api.post("/api/权威刷新回填")
def 权威刷新回填(body: 窗体):
    return _run(析钉栈.权威刷新回填, body.名键)


@api.post("/api/半截回填")
def 半截回填(body: 窗体):
    return _run(析钉栈.半截回填, body.名键)


@api.get("/api/析核对")
def 析核对():
    return _run(析钉栈.析核对)


# ---------------------------------------------------------------------------
# 投毒冲刷作用域（权威轴：区目录侧记账）
# ---------------------------------------------------------------------------

@api.post("/api/播种毒刷场景")
def 播种毒刷场景(body: 播种窗体):
    return _run(毒刷模块.播种毒刷场景, body.夹具名)


@api.post("/api/投毒冲刷")
def 投毒冲刷(body: 冲刷窗体):
    return _冲刷run(毒刷模块.冲刷入口, body.区号, body.名键, 条号=body.条号)


@api.post("/api/撕条")
def 撕条(body: 撕条窗体):
    return _冲刷run(毒刷模块.撕条, body.条号, 移除=body.移除)


@api.post("/api/全区清空")
def 全区清空(body: 区号窗体):
    return _冲刷run(毒刷模块.全区清空入口, body.区号)


@api.get("/api/冲刷核对/{strip_id}")
def 冲刷核对(strip_id: str):
    # 路径模板变量名须为 ASCII（Starlette 规则）；条号本身（含中文）作为值传入
    return _冲刷run(毒刷模块.旁听核对, strip_id)


@api.get("/api/全链核对")
def 全链核对():
    return _run(毒刷模块.全链旁听核对)


@api.get("/api/作用域对拍")
def 作用域对拍(区号: str = Query(...), 名键: str = Query("P1")):
    return _run(毒刷模块.作用域对拍, 区号, 名键)


@api.get("/api/冲刷样张")
def 冲刷样张(区号: str | None = None, 名键: str | None = None):
    return _run(毒刷模块.样张记录, 区号=区号, 名键=名键)


@api.get("/api/冲刷概况")
def 冲刷概况():
    return _run(毒刷模块.冲刷概况)
