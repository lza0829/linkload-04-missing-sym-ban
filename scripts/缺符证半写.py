# -*- coding: utf-8 -*-
"""scripts/缺符证半写.py — 缺符证半写拉起与清残回空（04 缺符拒落像）

流程（可重复执行，每次重建独立运行目录）：
  1. 装载料袋 fixtures/entry_miss_torn.json，铺出半写现场
     （半截 证-0201.json、未改名 证-0202.json.tmp、砍半 缺符链.jsonl）；
  2. 展示半写残件与 seed 水位（入口 _start 未定、像-0202 待落）；
  3. “拉起”后执行 gate.清残回空：删临时残件、剔半证、砍残日志，
     以 DB 证账为准原子重导 缺符链.json → 证链回空；
  4. 钉死红线：回空后映像本不得出现假落像；强落必须仍吃 入口符未定 红，
     并重建一张三栏完整的缺符证；
  5. 导出缺符链并打印缺符号与像号同屏。

用法：python3 scripts/缺符证半写.py [--dir 运行目录]
退出码 0 = 半写清残回空且失败闭符合；非 0 = 有残件未清/假落像/错码漂移。
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass

ROOT = Path(__file__).resolve().parents[1]
MOD_DIR = ROOT / "backend" / "app" / "modules" / "缺符拒落像"
sys.path.insert(0, str(MOD_DIR))

import entry_miss_gate as gate  # noqa: E402

料 = ROOT / "fixtures" / "entry_miss_torn.json"
票 = "像-0202"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / ".entry_miss_run" / "半写"))
    args = ap.parse_args()
    工 = Path(args.dir)
    if 工.exists():
        shutil.rmtree(工)
    工.mkdir(parents=True, exist_ok=True)
    库 = 工 / "linkload.db"
    链目录 = 工 / "缺符链"

    print("=" * 72)
    print("缺符证半写 · 拉起清残回空 · 04-missing-sym-ban")
    print("料袋:", 料)
    print("运行目录:", 工)
    装 = gate.装载料袋(库, 料, 工目录=工)
    print("已铺半写残件:")
    for p in 装["残件"]:
        print("  -", Path(p).relative_to(工))
    print("seed 水位:", gate.水位(库), "（入口 _start 未定，票", 票, "待落）")
    print("=" * 72)

    失败: list[str] = []

    # ---------- 半写现场快照 ----------
    print("\n[半写现场] 链目录内容：")
    for p in sorted(链目录.iterdir()):
        正文 = p.read_text(encoding="utf-8", errors="replace")
        print(f"  {p.name} ({p.stat().st_size}B): {正文[:60]!r}{'...' if len(正文) > 60 else ''}")

    # ---------- 拉起清残 ----------
    print("\n[拉起] 执行 清残回空 ...")
    rep = gate.清残回空(库, 链目录)
    print("  删临时残件:", rep["清残"])
    print("  剔半证文件:", rep["剔半证"])
    print("  砍日志残行:", rep["砍尾"])
    print(f"  有效证数={rep['有效证数']} 链态={rep['链态']} 链文件={Path(rep['链文件']).name}")

    剩余 = sorted(p.name for p in 链目录.iterdir())
    for 残 in ("证-0201.json", "证-0202.json.tmp", "缺符链.jsonl"):
        if 残 in 剩余:
            失败.append(f"清残后仍有残件 {残}: {剩余}")
    if rep["链态"] != "空" or rep["有效证数"] != 0:
        失败.append(f"清残后未回空: {rep}")
    链快照 = json.loads((链目录 / "缺符链.json").read_text(encoding="utf-8"))
    if 链快照["证数"] != 0 or 链快照["链"] != []:
        失败.append(f"导出链未回空: {链快照}")

    # ---------- 禁假落像 + 强落看红 + 重建证 ----------
    print("\n[红线] 半写回空后强落（期望红：入口符未定；不得假落像）")
    r = gate.强落(库, 票)
    print("  强落回执:", {k: r.get(k) for k in ("ok", "错码", "像号", "像态")})
    print("  缺符证:", r.get("缺符证"))
    if r.get("ok") is not False or r.get("错码") != gate.错码_入口未定:
        失败.append(f"半写恢复后强落错码漂移/未拒: {r}")
    证 = r.get("缺符证") or {}
    if not all(证.get(k) for k in ("证号", "像号", "缺符名")):
        失败.append(f"重建缺符证三栏不全: {证}")
    if 证.get("像号") != 票 or 证.get("缺符名") != "_start":
        失败.append(f"重建证票号/缺符名串: {证}")

    with gate.连接(库) as con:
        img = con.execute("SELECT * FROM 映像本 WHERE 像号=?", (票,)).fetchone()
        对 = gate.链核对账(con)
        屏 = gate.同屏文本(gate.缺符同屏(con))
    if img["态"] != "待" or (img["入口址"] or "") != "":
        失败.append(f"半写拉起后出现假落像/空栏翻转: {dict(img)}")
    if 对["对账位"] != "平":
        失败.append(f"清残重建后对账不平: {对['问题']}")

    导出 = gate.导出链到库旁(库, 链目录)
    print("\n[导出缺符链]", 导出["路径"], "证数:", 导出["证数"])
    print("\n[缺符号与像号同屏]")
    print(屏)
    print("\n[对账]", gate.对账文本(对))
    print("水位:", gate.水位(库))

    print("\n" + "=" * 72)
    if 失败:
        print("半写结论：清残回空校验未通过 ✗")
        for i, e in enumerate(失败, 1):
            print(f"  {i}. {e}")
        return 1
    print("半写结论：残件清尽、证链回空、无假落像、强落再红且完整证重建 ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
