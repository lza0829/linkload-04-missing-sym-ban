# -*- coding: utf-8 -*-
"""test_入口定齐可落绿.py — 04 缺符拒落像 · 第二拍（绿）

定齐之后正例必须绿：
  1. entry_miss_ok 料先红出证，再把入口符号 ``_start`` 补定为 定（有址），
     同一像号 像-0101 强落 → 成功翻 落、入口址回填、旧开证同窗核销；
  2. 同票重复落为幂等回放（本次落定=False），映像本仍只有一行落态；
  3. 链核对账回 平，同屏转为 符定=是 / 像态=落；
  4. 真实底座服务链路（app.service，临时 数据目录）boot.o 归并→写笺→落盘全绿，
     且权威闸不误发缺符证；
  5. 同一服务层在“入口未定”料袋上调用 /api 背后的 service.落盘映像，
     仍被钉死错码 ``入口符未定`` 拦下并出证（证明闸已挂进真实落盘路径）。
"""
from __future__ import annotations

import os
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MOD_DIR = ROOT / "backend" / "app" / "modules" / "缺符拒落像"
sys.path.insert(0, str(MOD_DIR))
sys.path.insert(0, str(ROOT / "backend"))

import entry_miss_gate as gate  # noqa: E402

OK料 = ROOT / "fixtures" / "entry_miss_ok.json"


class _临时数据目录:
    """把 app.db 的 数据目录 环境变量切到临时目录，退出还原。"""

    def __init__(self) -> None:
        self.td = tempfile.TemporaryDirectory(prefix="entry_miss_green_app_")
        self.旧 = os.environ.get("数据目录")

    def __enter__(self) -> Path:
        os.environ["数据目录"] = self.td.name
        return Path(self.td.name)

    def __exit__(self, *exc) -> None:
        if self.旧 is None:
            os.environ.pop("数据目录", None)
        else:
            os.environ["数据目录"] = self.旧
        self.td.cleanup()


def test_补定入口后同票落绿_旧证核销():
    td = tempfile.TemporaryDirectory(prefix="entry_miss_green_")
    try:
        库 = Path(td.name) / "linkload.db"
        工 = Path(td.name) / "work"
        gate.装载料袋(库, OK料, 工目录=工)

        红 = gate.强落(库, "像-0101")
        assert 红["ok"] is False and 红["错码"] == "入口符未定"
        assert 红["缺符证"]["证号"] == "证-0001"

        补 = gate.补定入口(库, 符号="_start", 址值="0x4000")
        assert 补["ok"] and 补["址值"] == "0x4000"

        绿 = gate.强落(库, "像-0101")
        assert 绿["ok"] is True, 绿
        assert 绿["入口址"] == "0x4000"
        assert 绿["本次落定"] is True
        assert 绿["核销证"] == ["证-0001"]

        with gate.连接(库) as con:
            img = con.execute("SELECT * FROM 映像本 WHERE 像号='像-0101'").fetchone()
            对账 = gate.链核对账(con)
            行 = next(x for x in gate.缺符同屏(con) if x["像号"] == "像-0101")
            证 = con.execute("SELECT * FROM 缺符证 WHERE 证号='证-0001'").fetchone()
        assert img["态"] == "落" and img["入口址"] == "0x4000"
        assert 证["态"] == "闭" and 证["核销时刻"]
        assert 对账["对账位"] == "平", 对账["问题"]
        assert 行["入口符定"] == "是" and 行["像态"] == "落" and 行["入口址"] == "0x4000"

        # 同票再落：幂等回放，不产生第二次落定、不报错
        再 = gate.强落(库, "像-0101")
        assert 再["ok"] is True and 再["本次落定"] is False and 再["已先落"] is True
        with gate.连接(库) as con:
            n = con.execute("SELECT COUNT(*) c FROM 映像本 WHERE 像号='像-0101' AND 态='落'").fetchone()["c"]
        assert n == 1
    finally:
        td.cleanup()


def test_底座服务链路定齐_落盘全绿_闸不滥发证():
    with _临时数据目录() as d:
        from app import seed, service

        seed.初始化库()
        assert service.链面清匣()["ok"] is True
        r = service.纳入目标件("boot.o")
        assert r["ok"] is True, r
        r = service.归并符号()
        assert r["ok"] is True and r["归并数"] == 2, r
        while True:
            x = service.写重定位()
            if not x.get("ok"):
                break
        r = service.落盘映像()
        assert r["ok"] is True, r
        assert r["入口址"] and r["像号"]
        核 = service.链核位()
        assert 核["核对位"] == "通过", 核
        # 定齐正例不得产生任何缺符证
        assert gate.翻证(d / "linkload.db") == []
        屏 = service.缺符同屏览()
        assert 屏["对账位"] == "平", 屏["问题"]


def test_服务层遇入口未定_拒落出证_错码钉死():
    with _临时数据目录() as d:
        from app import seed, service

        seed.初始化库()
        库 = d / "linkload.db"
        # 把入口未定料袋装进真实服务库（清掉 seed 的 boot 账）
        gate.装载料袋(库, OK料, 工目录=d / "work")
        # 料袋里 init 已 定、笺-0101 已写，满足底座“未齐链”之外的链齐条件
        r = service.落盘映像()
        assert r["ok"] is False, r
        assert r["错码"] == "入口符未定", r
        assert r["缺符名"] == "_start"
        assert r["缺符证号"] and r["缺符证号"].startswith("证-")
        assert r["像号"] and r["像号"].startswith("像-")
        证链 = gate.翻证(库)
        assert len(证链) == 1
        assert 证链[0]["证号"] == r["缺符证号"]
        assert 证链[0]["像号"] == r["像号"]
        with gate.连接(库) as con:
            img = con.execute("SELECT * FROM 映像本 WHERE 像号=?", (r["像号"],)).fetchone()
        assert img["态"] == "待" and (img["入口址"] or "") == ""
        屏 = service.缺符同屏览()
        assert "像-0101" in 屏["同屏"] and "_start" in 屏["同屏"]
        assert r["缺符证号"] in 屏["同屏"]


def _跑全部() -> int:
    失败 = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception:  # noqa: BLE001
                失败 += 1
                print(f"FAIL {name}")
                traceback.print_exc()
    print(f"\n[test_入口定齐可落绿] {'全绿' if 失败 == 0 else str(失败) + ' 项红'}")
    return 1 if 失败 else 0


if __name__ == "__main__":
    sys.exit(_跑全部())
