# -*- coding: utf-8 -*-
"""scripts/入口落像对撞.py — 真双线程落盘对撞（04 缺符拒落像）

不是协程、不是串行模拟：这里起两个真实 OS 线程，用 threading.Barrier 同时冲向
同一张像票的落盘裁决，每个线程在 gate.强落 内开自己的 sqlite 连接与
BEGIN IMMEDIATE 写事务。

两场对撞，都必须失败闭 / 一致收口：
  对撞一（红闸）：entry_miss_ok，入口 _start 仍未定 → 双线程都必须被
                  错码 入口符未定 拒落；像落水位 0；两张证各自严格挂 像-0101。
  对撞二（绿票争）：补定 _start 后，双线程同争 像-0101 → 恰一个线程完成
                  待→落 条件翻转（本次落定=True），另一个幂等回放（已先落）；
                  映像本最终只有一行落态、入口址正确；对账为 平。

用法：python3 scripts/入口落像对撞.py [--dir 运行目录]
退出码 0 = 对撞收口全部符合；非 0 = 出现假落/串票/异常/双落。
"""
from __future__ import annotations

import argparse
import shutil
import sys
import threading
import time
import traceback
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass

ROOT = Path(__file__).resolve().parents[1]
MOD_DIR = ROOT / "backend" / "app" / "modules" / "缺符拒落像"
sys.path.insert(0, str(MOD_DIR))

import entry_miss_gate as gate  # noqa: E402

料 = ROOT / "fixtures" / "entry_miss_ok.json"
票 = "像-0101"


class 对撞场:
    def __init__(self, 库: Path, 场次: str):
        self.库 = 库
        self.场次 = 场次
        self.屏障 = threading.Barrier(2)
        self.结果: list[dict] = []
        self.异常: list[str] = []
        self.锁 = threading.Lock()

    def _冲(self, 线号: int) -> None:
        tid = threading.get_ident()
        try:
            self.屏障.wait()  # 两线程同时释放，最大化写对撞
            t0 = time.perf_counter()
            r = gate.强落(self.库, 票)
            耗时 = (time.perf_counter() - t0) * 1000
            with self.锁:
                self.结果.append({"线号": 线号, "线程": tid, "耗时ms": round(耗时, 2), "r": r})
            print(f"  [线程{线号} ident={tid}] {self.场次} 回执: "
                  f"ok={r.get('ok')} 错码={r.get('错码')!r} "
                  f"本次落定={r.get('本次落定')} 证号={ (r.get('缺符证') or {}).get('证号') } "
                  f"({耗时}ms)")
        except Exception:  # noqa: BLE001
            with self.锁:
                self.异常.append(f"线程{线号} ident={tid}\n{traceback.format_exc()}")
            print(f"  [线程{线号}] 抛异常（失败闭也不允许逃逸）：")
            traceback.print_exc()

    def 跑(self) -> None:
        线程s = [threading.Thread(target=self._冲, args=(i,), name=f"落像对撞-{self.场次}-{i}")
                 for i in (1, 2)]
        for t in 线程s:
            t.start()
        for t in 线程s:
            t.join(timeout=60)
        for t in 线程s:
            if t.is_alive():
                self.异常.append(f"线程 {t.name} 60s 未结束（死锁？）")


def _查库(库: Path) -> dict:
    # 全程只用一条连接：切勿在持有外层事务时再开 gate.水位(库)（会自锁）。
    with gate.连接(库) as con:
        gate.ensure_schema(con)
        img = con.execute("SELECT * FROM 映像本 WHERE 像号=?", (票,)).fetchone()
        证 = gate.读缺符证(con, 票)
        对 = gate.链核对账(con)
        水 = {
            "件入": con.execute("SELECT COUNT(*) c FROM 目标匣 WHERE 态 IN ('入','并')").fetchone()["c"],
            "符定": con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"],
            "笺写": con.execute("SELECT COUNT(*) c FROM 重定位笺 WHERE 态='写'").fetchone()["c"],
            "像落": con.execute("SELECT COUNT(*) c FROM 映像本 WHERE 态='落'").fetchone()["c"],
            "像待": con.execute("SELECT COUNT(*) c FROM 映像本 WHERE 态='待'").fetchone()["c"],
            "缺符证": con.execute(f"SELECT COUNT(*) c FROM {gate.证表}").fetchone()["c"],
            "开证": con.execute(f"SELECT COUNT(*) c FROM {gate.证表} WHERE 态='开'").fetchone()["c"],
        }
    return {"img": dict(img) if img else None, "证": 证, "对账": 对, "水": 水}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / ".entry_miss_run" / "对撞"))
    args = ap.parse_args()
    工 = Path(args.dir)
    if 工.exists():
        shutil.rmtree(工)
    工.mkdir(parents=True, exist_ok=True)
    库 = 工 / "linkload.db"

    print("=" * 72)
    print("入口落像真双线程对撞 · 04-missing-sym-ban")
    print("料袋:", 料)
    print("运行目录:", 工)
    gate.装载料袋(库, 料, 工目录=工 / "work")
    print("seed 水位:", gate.水位(库), "（入口 _start 未定，票", 票, "待落）")
    print("=" * 72)

    失败: list[str] = []

    # ---------- 对撞一：红闸双拒 ----------
    print("\n[对撞一] 入口未定 × 真双线程同时强落（期望双红、失败闭）")
    场1 = 对撞场(库, "红闸")
    场1.跑()
    if 场1.异常:
        失败 += [f"对撞一线程异常: {e}" for e in 场1.异常]
    if len(场1.结果) != 2:
        失败.append(f"对撞一应收回 2 份回执，实得 {len(场1.结果)}")
    for x in 场1.结果:
        r = x["r"]
        if r.get("ok") is not False or r.get("错码") != gate.错码_入口未定:
            失败.append(f"对撞一 线程{x['线号']} 未被钉死错码拦截: {r}")
        证 = r.get("缺符证") or {}
        if 证.get("像号") != 票 or not 证.get("证号"):
            失败.append(f"对撞一 线程{x['线号']} 缺符证票号串/缺栏: {证}")
    态1 = _查库(库)
    if 态1["水"]["像落"] != 0 or 态1["img"]["态"] != "待":
        失败.append(f"对撞一后出现假落像: img={态1['img']} 水位={态1['水']}")
    if len(态1["证"]) != 2 or any(c["像号"] != 票 for c in 态1["证"]):
        失败.append(f"对撞一证账异常（应 2 张且同票）: {[ (c['证号'],c['像号']) for c in 态1['证'] ]}")
    if 态1["对账"]["对账位"] != "平":
        失败.append(f"对撞一对账不平: {态1['对账']['问题']}")
    print("对撞一证链:", [(c["证号"], c["像号"], c["缺符名"], c["态"]) for c in 态1["证"]])
    print("对撞一对账:", gate.对账文本(态1["对账"]))

    # ---------- 补定 ----------
    print("\n[补定] 把入口 _start 补定为 定（0x4000），进入定齐态")
    补 = gate.补定入口(库, 符号="_start", 址值="0x4000")
    print(" ", 补)

    # ---------- 对撞二：绿票双争 ----------
    print("\n[对撞二] 定齐 × 真双线程同争一张待票（期望恰一落定、另一幂等回放）")
    场2 = 对撞场(库, "绿票")
    场2.跑()
    if 场2.异常:
        失败 += [f"对撞二线程异常: {e}" for e in 场2.异常]
    if len(场2.结果) != 2:
        失败.append(f"对撞二应收回 2 份回执，实得 {len(场2.结果)}")
    落定数 = sum(1 for x in 场2.结果 if x["r"].get("本次落定") is True)
    成功数 = sum(1 for x in 场2.结果 if x["r"].get("ok") is True)
    if 落定数 != 1:
        失败.append(f"对撞二应恰有 1 个线程完成待→落，实得 {落定数}；回执={[x['r'] for x in 场2.结果]}")
    if 成功数 != 2:
        失败.append(f"对撞二两个线程都应得到成功/幂等回执，成功数={成功数}")
    态2 = _查库(库)
    if not 态2["img"] or 态2["img"]["态"] != "落" or 态2["img"]["入口址"] != "0x4000":
        失败.append(f"对撞二后映像本状态错误: {态2['img']}")
    if 态2["水"]["像落"] != 1:
        失败.append(f"对撞二后像落水位应为 1，实得 {态2['水']['像落']}")
    if 态2["对账"]["对账位"] != "平":
        失败.append(f"对撞二对账不平: {态2['对账']['问题']}")
    print("对撞二最终像行:", dict(态2["img"]))
    print("对撞二证态:", [(c["证号"], c["态"]) for c in 态2["证"]])
    print("对撞二对账:", gate.对账文本(态2["对账"]))
    print("\n同屏：")
    with gate.连接(库) as con:
        print(gate.同屏文本(gate.缺符同屏(con)))

    print("\n" + "=" * 72)
    if 失败:
        print("对撞结论：失败闭校验未通过 ✗")
        for i, e in enumerate(失败, 1):
            print(f"  {i}. {e}")
        return 1
    print("对撞结论：真双线程下红闸双拒失败闭、绿票恰一落定无串无重，全部符合 ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
