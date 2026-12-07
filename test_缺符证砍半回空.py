# -*- coding: utf-8 -*-
"""test_缺符证砍半回空.py — 04 缺符拒落像 · 第三拍（半写回空）

料袋 entry_miss_torn 铺出三类半写现场：
  · 缺符链/证-0201.json —— 证 JSON 写了半截（不成形）；
  · 缺符链/证-0202.json.tmp —— 临时残件未原子改名；
  · 缺符链/缺符链.jsonl —— 末行砍半无换行。

验收点：
  1. 拉起清残（gate.清残回空）后：临时残件删除、半证剔除、残日志砍净；
  2. 以 DB 证账为准重导链文件，DB 无完整证 → 链态回空（有效证数 0，缺符链.json 为 []）；
  3. 回空后映像本 像-0202 仍是 待，绝无假落像（半写拉起后禁假落像）；
  4. 清残后再强落 → 仍被 入口符未定 红拦，并新出一张完整证（链路可重建）；
  5. 对“好行+半行”的 jsonl 砍尾逻辑单独验证：好行保留、半行砍掉。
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

TORN料 = ROOT / "fixtures" / "entry_miss_torn.json"


def test_半写现场齐备_清残后链回空():
    td = tempfile.TemporaryDirectory(prefix="entry_miss_torn_")
    try:
        根 = Path(td.name)
        库 = 根 / "linkload.db"
        工 = 根 / "work"
        链目录 = 工 / "缺符链"
        gate.装载料袋(库, TORN料, 工目录=工)

        assert (链目录 / "证-0201.json").exists()
        assert (链目录 / "证-0202.json.tmp").exists()
        assert (链目录 / "缺符链.jsonl").exists()
        # 半证文件确实解析不成完整证
        try:
            json.loads((链目录 / "证-0201.json").read_text(encoding="utf-8"))
            raise AssertionError("半截证 JSON 不应可解析")
        except json.JSONDecodeError:
            pass

        rep = gate.清残回空(库, 链目录)
        assert rep["ok"] is True
        assert "证-0202.json.tmp" in rep["清残"], rep
        assert "缺符链.jsonl" in rep["清残"] or "缺符链.jsonl" in rep["砍尾"], rep
        assert "证-0201.json" in rep["剔半证"], rep
        assert rep["有效证数"] == 0
        assert rep["链态"] == "空", rep

        剩余 = sorted(p.name for p in 链目录.iterdir())
        assert "证-0201.json" not in 剩余
        assert "证-0202.json.tmp" not in 剩余
        assert "缺符链.jsonl" not in 剩余
        assert "缺符链.json" in 剩余
        payload = json.loads((链目录 / "缺符链.json").read_text(encoding="utf-8"))
        assert payload["证数"] == 0 and payload["链"] == []

        assert gate.翻证(库) == []
        水 = gate.水位(库)
        assert 水["像落"] == 0 and 水["像待"] == 1
    finally:
        td.cleanup()


def test_半写拉起后禁假落像_强落仍红且可重建完整证():
    td = tempfile.TemporaryDirectory(prefix="entry_miss_torn2_")
    try:
        根 = Path(td.name)
        库 = 根 / "linkload.db"
        工 = 根 / "work"
        链目录 = 工 / "缺符链"
        gate.装载料袋(库, TORN料, 工目录=工)
        gate.清残回空(库, 链目录)

        r = gate.强落(库, "像-0202")
        assert r["ok"] is False
        assert r["错码"] == "入口符未定", r
        证 = r["缺符证"]
        assert 证["证号"] == "证-0001"  # 清库后证序归零，重建从 0001 起
        assert (证["像号"], 证["缺符名"]) == ("像-0202", "_start")

        with gate.连接(库) as con:
            img = con.execute("SELECT * FROM 映像本 WHERE 像号='像-0202'").fetchone()
            对账 = gate.链核对账(con)
        assert img["态"] == "待", "半写恢复后不得出现假落像"
        assert 对账["对账位"] == "平", 对账["问题"]

        导出 = gate.导出链到库旁(库, 链目录)
        payload = json.loads(Path(导出["路径"]).read_text(encoding="utf-8"))
        assert payload["证数"] == 1
        assert payload["链"][0]["证号"] == "证-0001"
        # 原子导出不留 tmp
        assert not list(链目录.glob("*.tmp-*"))
    finally:
        td.cleanup()


def test_jsonl好行保留半行砍尾():
    td = tempfile.TemporaryDirectory(prefix="entry_miss_chop_")
    try:
        根 = Path(td.name)
        库 = 根 / "linkload.db"
        链目录 = 根 / "链"
        链目录.mkdir(parents=True)
        好 = json.dumps({"证号": "证-1", "像号": "像-1", "缺符名": "_start"}, ensure_ascii=False)
        (链目录 / "缺符链.jsonl").write_text(
            好 + "\n" + '{"证号": "证-2", "像号": "像-1", "缺符名": "_star',
            encoding="utf-8",
        )
        rep = gate.清残回空(库, 链目录)
        assert "缺符链.jsonl" in rep["砍尾"], rep
        新 = (链目录 / "缺符链.jsonl").read_text(encoding="utf-8")
        assert 好 in 新
        # 半行所属的 证-2 残记录必须被砍净；留下的每一行都得是完整 JSON
        assert "证-2" not in 新
        for line in 新.splitlines():
            assert json.loads(line)["证号"] == "证-1"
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
    print(f"\n[test_缺符证砍半回空] {'全绿' if 失败 == 0 else str(失败) + ' 项红'}")
    return 1 if 失败 else 0


if __name__ == "__main__":
    sys.exit(_跑全部())
