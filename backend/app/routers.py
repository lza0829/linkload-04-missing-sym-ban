from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import service

api = APIRouter(prefix="/api")


class 目标体(BaseModel):
    件名: str = Field(default="boot.o")


class 补定体(BaseModel):
    符号: str | None = Field(default=None, description="要补定的入口符号；缺省取入口前缀命中者")
    址值: str | None = Field(default=None, description="入口址；缺省由下一址分配")


@api.get("/链况览")
def 链况览():
    return service.链况览()


@api.get("/列表/{name}")
def 列表(name: str):
    return service.列表(name)


@api.get("/链核位")
def 链核位():
    return service.链核位()


@api.post("/链面清匣")
def 链面清匣():
    return service.链面清匣()


@api.post("/纳入目标件")
def 纳入目标件(body: 目标体):
    return service.纳入目标件(body.件名)


@api.post("/归并符号")
def 归并符号():
    return service.归并符号()


@api.post("/写重定位")
def 写重定位():
    return service.写重定位()


@api.post("/落盘映像")
def 落盘映像():
    return service.落盘映像()


@api.post("/钉段映轨")
def 钉段映轨():
    return service.钉段映轨()


@api.post("/抽装载谱")
def 抽装载谱():
    return service.抽装载谱()


@api.post("/打半截链票")
def 打半截链票():
    return service.打半截链票()


# ---------------------------------------------------------------- 04 缺符拒落像

@api.get("/缺符同屏")
def 缺符同屏():
    """链核位列：像号 / 缺符证有无 / 入口符定 / 像态 同屏。"""
    return service.缺符同屏览()


@api.get("/缺符证")
def 读缺符证(像号: str | None = None):
    """翻缺符证（证号、像号、缺符名）；可按像号过滤。"""
    return service.读缺符证(像号)


@api.post("/缺符链导出")
def 导出缺符链():
    """导出缺符证号链（原子写 缺符链.json）。"""
    return service.导出缺符链()


@api.post("/入口补定")
def 入口补定(body: 补定体):
    """补定入口符号（补定复测转绿）。"""
    return service.补定入口符(body.符号, body.址值)


@api.post("/缺符证清残")
def 缺符证清残():
    """半写拉起后的清残回空。"""
    return service.清缺符残()
