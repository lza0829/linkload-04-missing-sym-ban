# -*- coding: utf-8 -*-
"""scripts/联调入口四拍.py — 04 缺符拒落像 联调总排（红→绿→半写回空→揭证再红）

把任务要求的联调链条在一个独立运行目录里顺序走完，并在末尾点验“04 水位可回翻”
（链面清匣 → 水位归零 → 重新播种仍可回到红）。四拍分别对应四个验收测试文件：

  第一拍 入口未定落像红   —— entry_miss_ok，强落被 入口符未定 钉死，出证同屏；
  第二拍 定齐可落绿       —— 补定 _start 后同票落绿，旧证核销，对账平；
  第三拍 半写回空         —— entry_miss_torn，铺半写→清残回空→无假落像→强落再红；
  第四拍 揭证再落红       —— 回到 ok 料：导出缺符链、同屏揭证，不补定再落仍红；
  回翻点验                —— 清匣后水位全 0，重播种后红态可复现（可回翻）。

用法：python3 scripts/联调入口四拍.py [--dir 运行目录]
退出码 0 = 四拍 + 回翻全部符合。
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

OK料 = ROOT / "fixtures" / "entry_miss_ok.json"
TORN料 = ROOT / "fixtures" / "entry_miss_torn.json"

失败: list[str] = []


def 查(cond: bool, msg: str) -> None:
    print(("  ✓ " if cond else "  ✗ ") + msg)
    if not cond:
        失败.append(msg)


def 水位行(库: Path) -> str:
    w = gate.水位(库)
    return " ".join(f"{k}={v}" for k, v in w.items())


def 拍标题(n: str, t: str) -> None:
    print("\n" + "#" * 72)
    print(f"# {n} {t}")
    print("#" * 72)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / ".entry_miss_run" / "联调四拍"))
    args = ap.parse_args()
    工 = Path(args.dir)
    if 工.exists():
        shutil.rmtree(工)
    工.mkdir(parents=True, exist_ok=True)

    # ---------- 第一拍：入口未定落像红 ----------
    拍标题("第一拍", "入口未定落像红（entry_miss_ok / 像-0101）")
    库1 = 工 / "拍1_红.db"
    链1 = 工 / "拍1_链"
    gate.装载料袋(库1, OK料, 工目录=工 / "拍1")
    print("  seed 水位:", 水位行(库1))
    r1 = gate.强落(库1, "像-0101")
    print("  强落回执:", {k: r1.get(k) for k in ("ok", "错码", "像号", "像态")})
    查(r1["ok"] is False and r1["错码"] == "入口符未定", "错码钉死 入口符未定")
    证1 = r1["缺符证"]
    查((证1["证号"], 证1["像号"], 证1["缺符名"]) == ("证-0001", "像-0101", "_start"),
       f"缺符证三栏齐备且同票：{证1['证号']} / {证1['像号']} / {证1['缺符名']}")
    with gate.连接(库1) as con:
        屏 = gate.同屏文本(gate.缺符同屏(con))
        对1 = gate.链核对账(con)
    print(屏)
    查("像-0101" in 屏 and "_start" in 屏 and "证-0001" in 屏, "缺符号与像号同屏")
    查(对1["对账位"] == "平", "红态下账平（待票+开证一致）")
    gate.导出链到库旁(库1, 链1)
    print("  导出链:", 链1 / "缺符链.json")

    # ---------- 第二拍：定齐可落绿（同一库同票延续） ----------
    拍标题("第二拍", "补定入口 → 定齐可落绿（同票 像-0101）")
    补 = gate.补定入口(库1, 符号="_start", 址值="0x4000")
    print("  补定回执:", 补)
    r2 = gate.强落(库1, "像-0101")
    print("  强落回执:", {k: r2.get(k) for k in ("ok", "错码", "入口址", "本次落定", "核销证")})
    查(r2["ok"] is True and r2["入口址"] == "0x4000" and r2["本次落定"] is True,
       "定齐后同票落绿、入口址回填、完成待→落翻转")
    再落 = gate.强落(库1, "像-0101")
    查(再落["ok"] is True and 再落["本次落定"] is False, "同票重复落幂等回放，不双落")
    with gate.连接(库1) as con:
        对2 = gate.链核对账(con)
        print(gate.同屏文本(gate.缺符同屏(con)))
    查(对2["对账位"] == "平", "绿态对账平，旧开证已核销")
    print("  落后水位:", 水位行(库1))

    # ---------- 第三拍：半写回空 ----------
    拍标题("第三拍", "缺符证半写 → 清残回空（entry_miss_torn / 像-0202）")
    库3 = 工 / "拍3_半写.db"
    工3 = 工 / "拍3"
    链3 = 工3 / "缺符链"
    gate.装载料袋(库3, TORN料, 工目录=工3)
    print("  半写残件:", [p.name for p in 链3.iterdir()])
    清 = gate.清残回空(库3, 链3)
    print("  清残:", {k: 清[k] for k in ("清残", "剔半证", "砍尾", "有效证数", "链态")})
    查(清["链态"] == "空" and 清["有效证数"] == 0, "清残后证链回空")
    查(not list(链3.glob("*.tmp")) and not list(链3.glob("证-*.json")), "临时残件与半证文件清尽")
    r3 = gate.强落(库3, "像-0202")
    print("  回空后强落:", {k: r3.get(k) for k in ("ok", "错码", "像态")}, "证号=", r3["缺符证"]["证号"])
    查(r3["ok"] is False and r3["错码"] == "入口符未定", "半写拉起后强落仍红（失败闭）")
    with gate.连接(库3) as con:
        img3 = con.execute("SELECT 态 FROM 映像本 WHERE 像号='像-0202'").fetchone()["态"]
        对3 = gate.链核对账(con)
    查(img3 == "待", "半写恢复后禁假落像（票仍待）")
    查(对3["对账位"] == "平", "重建完整证后对账平")
    print("  拍3水位:", 水位行(库3))

    # ---------- 第四拍：揭证再落红 ----------
    拍标题("第四拍", "揭证导出 → 再落红（entry_miss_ok 新库，不补定）")
    库4 = 工 / "拍4_揭证.db"
    链4 = 工 / "拍4_链"
    gate.装载料袋(库4, OK料, 工目录=工 / "拍4")
    gate.强落(库4, "像-0101")  # 首张证
    导 = gate.导出链到库旁(库4, 链4)
    链内容 = json.loads(Path(导["路径"]).read_text(encoding="utf-8"))
    print("  揭证导出:", 导["路径"], "证数=", 导["证数"],
          "首证=", {k: 链内容["链"][0][k] for k in ("证号", "像号", "缺符名")})
    查(链内容["证数"] == 1 and 链内容["链"][0]["缺符名"] == "_start", "缺符链可翻可导出（三栏）")
    r4 = gate.强落(库4, "像-0101")  # 揭证后不补定，再落
    print("  揭证后再强落:", {k: r4.get(k) for k in ("ok", "错码")}, "新证=", r4["缺符证"]["证号"])
    查(r4["ok"] is False and r4["错码"] == "入口符未定", "揭证不放行，再落仍红")
    链4账 = gate.翻证(库4)
    查([c["证号"] for c in 链4账] == ["证-0001", "证-0002"]
       and all(c["像号"] == "像-0101" for c in 链4账), "证链单调且同票不串邻像")

    # 对账红线演示：注入“无证却落”拧花
    with gate.连接(库4) as con:
        con.execute("INSERT INTO 映像本(像号,入口址,字节长,态) VALUES('像-0102','',256,'落')")
        坏对 = gate.链核对账(con)
    print("  注入拧花（像-0102 无证点落）后对账:", 坏对["对账位"])
    for q in 坏对["问题"]:
        print("   ", q["错码"], q["像号"], "—", q["说明"][:48])
    查(坏对["对账位"] == "错" and any(q["像号"] == "像-0102" for q in 坏对["问题"]),
       "无证却映像落态上涨 → 对账即错")

    # ---------- 回翻点验：04 水位可回翻 ----------
    拍标题("回翻点验", "链面清匣 → 04 水位归零 → 重播种红态可复现")
    # 直接用 gate 的库做一次“清匣”（等价 service.链面清匣 的账册清空）
    with gate.连接(库4) as con:
        gate.ensure_schema(con)
        for t in ("段映轨", "装载谱", gate.证表, "重定位笺", "映像本", "符号簿", "目标匣"):
            con.execute(f"DELETE FROM {t}")
        con.execute("UPDATE 元 SET 值='0' WHERE 键='缺符证序'")
    print("  清匣后水位:", 水位行(库4))
    查(gate.水位(库4)["像落"] == 0 and gate.水位(库4)["缺符证"] == 0
       and gate.水位(库4)["件入"] == 0, "清匣后 04 水位全部回空（可回翻）")
    gate.装载料袋(库4, OK料, 工目录=工 / "拍4_重播")
    r5 = gate.强落(库4, "像-0101")
    查(r5["ok"] is False and r5["错码"] == "入口符未定" and r5["缺符证"]["证号"] == "证-0001",
       "回翻后重新播种，红态与证序可复现")
    print("  重播后水位:", 水位行(库4))

    print("\n" + "=" * 72)
    if 失败:
        print(f"联调四拍结论：{len(失败)} 项不符合 ✗")
        for i, m in enumerate(失败, 1):
            print(f"  {i}. {m}")
        return 1
    print("联调四拍结论：红→定齐绿→半写回空→揭证再红 全链贯通，04 水位可回翻 ✓")
    print("产物目录:", 工)
    return 0


if __name__ == "__main__":
    sys.exit(main())
