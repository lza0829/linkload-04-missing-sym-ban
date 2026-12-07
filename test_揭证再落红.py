# -*- coding: utf-8 -*-
"""test_揭证再落红.py — 04 缺符拒落像 · 第四拍（揭证再落红 + 对账抓拧花）

“揭证”= 翻出/导出缺符证号链并同屏核对。揭证本身不放行：入口仍未定时，
再次强落必须再红（错码钉死），证号链继续单调增长且每张证都钉死自己的像号
（邻像票禁串）。

另外钉死任务里的对账红线：
  · 有人把映像本点成落态、但入口符仍未定 / 入口址空栏 → 链核对账必须判 错；
  · 缺符证挂到不存在的像号（串票）→ 对账判 错；
  · 正常闸流程产生的证与票严格同号，绝不串邻像。
"""
from __future__ import annotations

import json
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


def test_揭证导出后再强落仍红_证链单调同票():
    td = tempfile.TemporaryDirectory(prefix="entry_miss_reveal_")
    try:
        根 = Path(td.name)
        库 = 根 / "linkload.db"
        工 = 根 / "work"
        链目录 = 工 / "缺符链"
        gate.装载料袋(库, OK料, 工目录=工)

        r1 = gate.强落(库, "像-0101")
        assert r1["ok"] is False and r1["错码"] == "入口符未定"
        assert r1["缺符证"]["证号"] == "证-0001"

        # 揭证：读证 + 导出链 + 同屏
        链1 = gate.翻证(库)
        assert [c["证号"] for c in 链1] == ["证-0001"]
        导出1 = gate.导出链到库旁(库, 链目录)
        p1 = Path(导出1["路径"])
        payload1 = json.loads(p1.read_text(encoding="utf-8"))
        assert payload1["证数"] == 1
        with gate.连接(库) as con:
            屏文 = gate.同屏文本(gate.缺符同屏(con))
        assert "像-0101" in 屏文 and "_start" in 屏文 and "证-0001" in 屏文

        # 揭证之后，入口仍未定 → 再落仍红
        r2 = gate.强落(库, "像-0101")
        assert r2["ok"] is False
        assert r2["错码"] == "入口符未定", r2
        assert r2["缺符证"]["证号"] == "证-0002"
        assert r2["缺符证"]["像号"] == "像-0101"
        assert r2["缺符证"]["缺符名"] == "_start"

        链2 = gate.翻证(库)
        assert [c["证号"] for c in 链2] == ["证-0001", "证-0002"]
        assert all(c["像号"] == "像-0101" for c in 链2), "同票链不得串到邻像"
        导出2 = gate.导出链到库旁(库, 链目录)
        payload2 = json.loads(Path(导出2["路径"]).read_text(encoding="utf-8"))
        assert payload2["证数"] == 2
        assert [c["链序"] for c in payload2["链"]] == [1, 2]

        # 两次红后像态依旧待、像落水位 0
        水 = gate.水位(库)
        assert 水["像落"] == 0 and 水["像待"] == 1 and 水["开证"] == 2
    finally:
        td.cleanup()


def test_无证却映像落态上涨_对账即错_拧花被抓():
    td = tempfile.TemporaryDirectory(prefix="entry_miss_twist_")
    try:
        库 = Path(td.name) / "linkload.db"
        gate.装载料袋(库, OK料, 工目录=Path(td.name) / "work")
        # 正常红一次（像-0101 有证）
        gate.强落(库, "像-0101")

        with gate.连接(库) as con:
            # 有人绕过闸，把邻票 像-0102 直接点成落态，入口址空栏、入口符仍未定
            con.execute(
                "INSERT INTO 映像本(像号,入口址,字节长,态) VALUES('像-0102','',256,'落')"
            )
            # 再把 像-0101 的入口址清空并保持落（模拟点成落态后的拧花）
            con.execute("UPDATE 映像本 SET 态='落', 入口址='' WHERE 像号='像-0101'")
            对 = gate.链核对账(con)

        assert 对["对账位"] == "错", 对
        码集 = {(q["像号"], q["错码"]) for q in 对["问题"]}
        assert ("像-0102", "入口符未定") in 码集, 码集
        assert ("像-0101", "入口符未定") in 码集, 码集
        assert any(q["像号"] == "像-0102" and "拧花" in q["说明"] for q in 对["问题"])

        # 同屏如实呈现四张列：像-0102 符定=否、像态=落、缺符证=无
        行0102 = next(r for r in 对["行"] if r["像号"] == "像-0102")
        assert 行0102["入口符定"] == "否" and 行0102["像态"] == "落"
        assert 行0102["缺符证有无"] == "无" and 行0102["证号"] == ""
    finally:
        td.cleanup()


def test_缺符证串挂邻像_对账判错_正常流程不串票():
    td = tempfile.TemporaryDirectory(prefix="entry_miss_cross_")
    try:
        库 = Path(td.name) / "linkload.db"
        gate.装载料袋(库, OK料, 工目录=Path(td.name) / "work")
        r = gate.强落(库, "像-0101")
        真证号 = r["缺符证"]["证号"]

        with gate.连接(库) as con:
            # 正常证严格挂 像-0101
            正常 = gate.读缺符证(con)
            assert all(c["像号"] == "像-0101" for c in 正常)
            # 注入一张串票证：挂到不存在的 像-9999（邻像票禁串的反例）
            con.execute(
                "INSERT INTO 缺符证(证号,像号,缺符名,入口前缀,错码,因由,时刻,链序,态)"
                " VALUES('证-0009','像-9999','_start','_start','入口符未定','串票注入',"
                f"'{gate.时刻()}',9,'开')"
            )
            对 = gate.链核对账(con)
        assert 对["对账位"] == "错"
        串 = [q for q in 对["问题"] if q["错码"] == "证挂无像"]
        assert len(串) == 1 and 串[0]["像号"] == "像-9999" and 串[0]["证号"] == "证-0009"
        # 真证号仍在链上且绑定正确
        assert gate.翻证(库, "像-0101")[0]["证号"] == 真证号
    finally:
        td.cleanup()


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
    print(f"\n[test_揭证再落红] {'全绿' if 失败 == 0 else str(失败) + ' 项红'}")
    return 1 if 失败 else 0


if __name__ == "__main__":
    sys.exit(_跑全部())
