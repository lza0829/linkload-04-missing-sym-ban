# -*- coding: utf-8 -*-
"""test_入口未定落像红.py — 04 缺符拒落像 · 第一拍（红）

料袋 entry_miss_ok：seed 入口前缀 ``_start`` 符号仍标 ``未定``（址值空栏），
映像本 ``像-0101`` 为 ``待`` 票。

钉死的验收点：
  1. 入口未定强落 → 失败，败方错码必须恰为 ``入口符未定``（错码钉死，不许漂移）；
  2. 同窗口翻得到缺符证，三栏齐备：证号 / 像号 / 缺符名；
  3. 缺符号与像号同屏（同一行同时出现 像-0101、_start、证号）；
  4. 拒落不得把映像本点成落态：像落水位不涨，票仍为 待、入口址仍空；
  5. 前缀整体缺失时，另一败方错码钉为 ``前缀入口缺``。

可被 pytest 收集，也可直接 ``python3 test_入口未定落像红.py`` 运行（仅依赖标准库）。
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
钉死错码 = "入口符未定"
钉死前缀缺 = "前缀入口缺"


def _备料(料路径: Path) -> tuple[tempfile.TemporaryDirectory, Path, Path]:
    td = tempfile.TemporaryDirectory(prefix="entry_miss_red_")
    根 = Path(td.name)
    库 = 根 / "linkload.db"
    工 = 根 / "work"
    gate.装载料袋(库, 料路径, 工目录=工)
    return td, 库, 工


def test_入口未定强落红_错码钉死():
    td, 库, _工 = _备料(OK料)
    try:
        r = gate.强落(库, "像-0101")
        assert r["ok"] is False, f"入口未定时必须拒落，却返回 {r}"
        assert r["错码"] == 钉死错码, f"败方错码漂移：{r['错码']!r} != {钉死错码!r}"
        assert r["像号"] == "像-0101"
        证 = r["缺符证"]
        assert 证["证号"].startswith("证-"), 证
        assert 证["像号"] == "像-0101", "缺符证像号必须与落像票同票"
        assert 证["缺符名"] == "_start", 证
        assert 证["错码"] == 钉死错码
        assert 证["链序"] == 1 and 证["态"] == "开"
    finally:
        td.cleanup()


def test_缺符证三栏可翻_缺符与像号同屏():
    td, 库, 工 = _备料(OK料)
    try:
        r = gate.强落(库, "像-0101")
        证号 = r["缺符证"]["证号"]

        证链 = gate.翻证(库, "像-0101")
        assert len(证链) == 1
        证 = 证链[0]
        assert all(证.get(k) for k in ("证号", "像号", "缺符名")), 证
        assert (证["证号"], 证["像号"], 证["缺符名"]) == (证号, "像-0101", "_start")

        with gate.连接(库) as con:
            rows = gate.缺符同屏(con)
            对账 = gate.链核对账(con)
        行 = next(x for x in rows if x["像号"] == "像-0101")
        assert 行["入口符定"] == "否"
        assert 行["像态"] == "待"
        assert 行["缺符证有无"] == "有"
        assert 行["证号"] == 证号
        assert 行["缺符名"] == "_start"
        屏文 = gate.同屏文本(rows)
        for 片段 in ("像-0101", "_start", 证号):
            assert 片段 in 屏文, f"同屏文本缺 {片段}：\n{屏文}"
        assert 对账["对账位"] == "平", 对账["问题"]

        导出 = gate.导出链到库旁(库, 工 / "缺符链")
        链文件 = Path(导出["路径"])
        assert 链文件.name == "缺符链.json" and 链文件.exists()
        payload = json.loads(链文件.read_text(encoding="utf-8"))
        assert payload["证数"] == 1
        assert payload["链"][0]["像号"] == "像-0101"
        assert payload["链"][0]["缺符名"] == "_start"
    finally:
        td.cleanup()


def test_拒落不涨像落水位_票仍待入口空():
    td, 库, _工 = _备料(OK料)
    try:
        assert gate.水位(库)["像落"] == 0
        r = gate.强落(库, "像-0101")
        assert r["ok"] is False
        水 = gate.水位(库)
        assert 水["像落"] == 0, "拒落不得让映像本落态上涨"
        assert 水["像待"] == 1 and 水["缺符证"] == 1 and 水["开证"] == 1
        with gate.连接(库) as con:
            img = con.execute("SELECT * FROM 映像本 WHERE 像号='像-0101'").fetchone()
        assert img["态"] == "待" and (img["入口址"] or "") == ""
    finally:
        td.cleanup()


def test_前缀入口整体缺失_错码钉为前缀入口缺():
    td = tempfile.TemporaryDirectory(prefix="entry_miss_prefix_")
    try:
        库 = Path(td.name) / "p.db"
        with gate.连接(库) as con:
            gate.ensure_schema(con)
            con.execute(
                "INSERT INTO 符号簿(符号,名文,件号,址值,态) VALUES('main','main','件-909','0x1000','定')"
            )
            con.execute(
                "INSERT INTO 映像本(像号,入口址,字节长,态) VALUES('像-0909','',256,'待')"
            )
            con.execute(
                "INSERT INTO 元(键,值) VALUES('入口前缀','_start') "
                "ON CONFLICT(键) DO UPDATE SET 值='_start'"
            )
        r = gate.强落(库, "像-0909")
        assert r["ok"] is False
        assert r["错码"] == 钉死前缀缺, r
        assert r["缺符证"]["缺符名"] == "_start"
        assert r["缺符证"]["错码"] == 钉死前缀缺
        assert gate.翻证(库, "像-0909")[0]["证号"]
    finally:
        td.cleanup()


def test_同窗异常失败闭_新票与证同回滚不留半账():
    """落盘票写入与缺符证在同一事务窗口；证账写入抛错时，新待票也必须回滚。"""
    td, 库, _工 = _备料(OK料)
    try:
        原记 = gate.记缺符证

        def 炸(*a, **k):
            raise RuntimeError("注入：缺符证写入失败")

        gate.记缺符证 = 炸  # type: ignore[assignment]
        try:
            try:
                gate.强落(库, "像-0777")  # 料袋里没有的新票：闸会先补待票再出证
                raise AssertionError("证账失败必须向上抛出（失败闭）")
            except RuntimeError as e:
                assert "注入" in str(e)
        finally:
            gate.记缺符证 = 原记  # type: ignore[assignment]

        with gate.连接(库) as con:
            n证 = con.execute("SELECT COUNT(*) c FROM 缺符证").fetchone()["c"]
            新票 = con.execute("SELECT 态 FROM 映像本 WHERE 像号='像-0777'").fetchone()
            旧票 = con.execute("SELECT 态 FROM 映像本 WHERE 像号='像-0101'").fetchone()["态"]
        assert n证 == 0, "回滚后不得留下缺符证"
        assert 新票 is None, "新票与证同窗口，必须一起回滚，不得留待票残行"
        assert 旧票 == "待", "播种票未被本次失败窗口改动"

        # 故障解除后正常红流程可重建（证序未被失败窗口污染）
        r = gate.强落(库, "像-0101")
        assert r["ok"] is False and r["错码"] == "入口符未定"
        assert r["缺符证"]["证号"] == "证-0001"
    finally:
        td.cleanup()


def test_邻题禁料名_装载直接拒收():
    td = tempfile.TemporaryDirectory(prefix="entry_miss_forbid_")
    try:
        坏料 = Path(td.name) / "bad.json"
        坏料.write_text(
            json.dumps({"料名": "封印拒落_seal_ban", "入口前缀": "_start",
                        "目标件": {"件号": "件-1", "件名": "x.o"}, "符号": [], "映像本": []},
                        ensure_ascii=False),
            encoding="utf-8",
        )
        try:
            gate.装载料袋(Path(td.name) / "b.db", 坏料, 工目录=Path(td.name) / "w")
            raise AssertionError("邻题禁料名必须被拒收")
        except gate.料袋错误 as e:
            assert "禁止进缺符袋" in str(e)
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
    print(f"\n[test_入口未定落像红] {'全绿' if 失败 == 0 else str(失败) + ' 项红'}")
    return 1 if 失败 else 0


if __name__ == "__main__":
    sys.exit(_跑全部())
