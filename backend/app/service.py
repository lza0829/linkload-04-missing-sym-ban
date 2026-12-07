from __future__ import annotations

import json

from app.db import connect, rows, data_dir
from app.modules.缺符拒落像 import entry_miss_gate as 缺闸


def _next(con, prefix: str) -> str:
    n = int(con.execute("SELECT 值 FROM 元 WHERE 键='序号'").fetchone()["值"]) + 1
    con.execute("UPDATE 元 SET 值=? WHERE 键='序号'", (str(n),))
    return f"{prefix}-{n:04d}"


def _next_addr(con) -> str:
    n = int(con.execute("SELECT 值 FROM 元 WHERE 键='下一址'").fetchone()["值"])
    con.execute("UPDATE 元 SET 值=? WHERE 键='下一址'", (str(n + 64),))
    return hex(n)


def 链况览() -> dict:
    con = connect()
    g = {
        "件入": con.execute("SELECT COUNT(*) c FROM 目标匣 WHERE 态 IN ('入','并')").fetchone()["c"],
        "符定": con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"],
        "笺写": con.execute("SELECT COUNT(*) c FROM 重定位笺 WHERE 态='写'").fetchone()["c"],
        "像落": con.execute("SELECT COUNT(*) c FROM 映像本 WHERE 态='落'").fetchone()["c"],
        "轨成": con.execute("SELECT COUNT(*) c FROM 段映轨 WHERE 结果文='成'").fetchone()["c"],
        "谱行": con.execute("SELECT COUNT(*) c FROM 装载谱").fetchone()["c"],
        "半截脏": con.execute("SELECT 值 FROM 元 WHERE 键='半截脏'").fetchone()["值"] == "1",
    }
    con.close()
    return g


def 列表(名: str) -> list[dict]:
    table = {
        "目标匣": "目标匣",
        "符号簿": "符号簿",
        "重定位笺": "重定位笺",
        "映像本": "映像本",
        "段映轨": "段映轨",
        "装载谱": "装载谱",
    }.get(名)
    if not table:
        return []
    con = connect()
    out = rows(con, f"SELECT * FROM {table} ORDER BY 1")
    con.close()
    return out


def 链核位() -> dict:
    g = 链况览()
    半截 = g["半截脏"]
    齐 = (not 半截) and g["件入"] > 0 and g["符定"] > 0 and g["像落"] > 0
    return {
        "核对位": "通过" if 齐 else "未齐",
        "件入": g["件入"],
        "符定": g["符定"],
        "像落": g["像落"],
        "半截脏": 半截,
    }


def 链面清匣() -> dict:
    con = connect()
    缺闸.ensure_schema(con)  # 确保缺符证表在场，清匣才能连证账一起归空
    for t in ("目标匣", "符号簿", "重定位笺", "映像本", "段映轨", "装载谱", 缺闸.证表):
        con.execute(f"DELETE FROM {t}")
    con.execute("UPDATE 元 SET 值='0' WHERE 键='半截脏'")
    con.execute("UPDATE 元 SET 值='0' WHERE 键='序号'")
    con.execute("UPDATE 元 SET 值='4096' WHERE 键='下一址'")
    con.execute(
        "INSERT INTO 元(键,值) VALUES('待并符','{}') ON CONFLICT(键) DO UPDATE SET 值='{}'"
    )
    con.execute(
        "INSERT INTO 元(键,值) VALUES('缺符证序','0') ON CONFLICT(键) DO UPDATE SET 值='0'"
    )
    con.commit()
    con.close()
    return {"ok": True, "件入": 0, "像落": 0}


def 纳入目标件(件名: str = "boot.o") -> dict:
    con = connect()
    packs = json.loads(con.execute("SELECT 值 FROM 元 WHERE 键='预置件'").fetchone()["值"])
    by = {p["件名"]: p for p in packs}
    if 件名 not in by:
        con.close()
        return {"ok": False, "错码": "无此件"}
    if con.execute("SELECT 1 FROM 目标匣 WHERE 件名=?", (件名,)).fetchone():
        con.close()
        return {"ok": False, "错码": "件已入"}
    p = by[件名]
    件号 = _next(con, "件")
    con.execute(
        "INSERT INTO 目标匣(件号,件名,架构文,态) VALUES(?,?,?,?)",
        (件号, p["件名"], p["架构文"], "入"),
    )
    row = con.execute("SELECT 值 FROM 元 WHERE 键='待并符'").fetchone()
    stash = json.loads(row["值"]) if row else {}
    stash[件号] = p.get("符号", [])
    con.execute(
        "INSERT INTO 元(键,值) VALUES('待并符',?) ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (json.dumps(stash, ensure_ascii=False),),
    )
    con.commit()
    行 = rows(con, "SELECT * FROM 目标匣 WHERE 件号=?", (件号,))
    con.close()
    return {"ok": True, "件号": 件号, "件名": 件名, "行": 行}


def 归并符号() -> dict:
    con = connect()
    if con.execute("SELECT 值 FROM 元 WHERE 键='半截脏'").fetchone()["值"] == "1":
        con.close()
        return {"ok": False, "错码": "半截脏"}
    obj = con.execute("SELECT * FROM 目标匣 WHERE 态='入' ORDER BY 件号 LIMIT 1").fetchone()
    if not obj:
        con.close()
        return {"ok": False, "错码": "无入件"}
    row = con.execute("SELECT 值 FROM 元 WHERE 键='待并符'").fetchone()
    stash = json.loads(row["值"]) if row else {}
    syms = stash.get(obj["件号"], ["_start"])
    added = []
    for name in syms:
        if con.execute("SELECT 1 FROM 符号簿 WHERE 符号=?", (name,)).fetchone():
            continue
        addr = _next_addr(con)
        con.execute(
            "INSERT INTO 符号簿(符号,名文,件号,址值,态) VALUES(?,?,?,?,?)",
            (name, name, obj["件号"], addr, "定"),
        )
        added.append(name)
        笺号 = _next(con, "笺")
        con.execute(
            "INSERT INTO 重定位笺(笺号,符号,偏移,态) VALUES(?,?,?,?)",
            (笺号, name, "0x10", "待"),
        )
    con.execute("UPDATE 目标匣 SET 态='并' WHERE 件号=?", (obj["件号"],))
    con.commit()
    con.close()
    return {"ok": True, "件号": obj["件号"], "归并数": len(added), "符号": added}


def 写重定位() -> dict:
    con = connect()
    note = con.execute("SELECT * FROM 重定位笺 WHERE 态='待' ORDER BY 笺号 LIMIT 1").fetchone()
    if not note:
        con.close()
        return {"ok": False, "错码": "无待笺"}
    sym = con.execute("SELECT * FROM 符号簿 WHERE 符号=? AND 态='定'", (note["符号"],)).fetchone()
    if not sym:
        con.close()
        return {"ok": False, "错码": "符未定"}
    con.execute("UPDATE 重定位笺 SET 态='写' WHERE 笺号=?", (note["笺号"],))
    con.commit()
    con.close()
    return {"ok": True, "笺号": note["笺号"], "符号": note["符号"], "址值": sym["址值"]}


def 落盘映像() -> dict:
    """落盘唯一入口：先过 entry_miss_gate 的【符号簿入口定态】权威闸。

    入口未定/前缀缺失 → 同事务写缺符证并拒落（错码钉死），失败闭；
    入口定齐 → 映像本待票翻落，再写段映轨/装载谱。
    """
    con = connect()
    try:
        if con.execute("SELECT 值 FROM 元 WHERE 键='半截脏'").fetchone()["值"] == "1":
            return {"ok": False, "错码": "半截脏"}
        n_sym = con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"]
        n_rel = con.execute("SELECT COUNT(*) c FROM 重定位笺 WHERE 态='写'").fetchone()["c"]
        if n_sym < 1 or n_rel < 1:
            return {"ok": False, "错码": "未齐链"}
        像号 = _next(con, "像")
        字节长 = 256 + n_sym * 32 + n_rel * 8
        裁 = 缺闸.裁决落像(con, 像号=像号, 字节长=字节长)
        if not 裁["ok"]:
            # 缺符证与拒落同窗口；顺手原子导出证链旁件，随后一起提交。
            缺闸.导出缺符链(con, data_dir() / "缺符链")
            con.commit()
            证 = 裁.get("缺符证") or {}
            return {
                "ok": False,
                "错码": 裁["错码"],
                "像号": 像号,
                "缺符证号": 证.get("证号"),
                "缺符名": 证.get("缺符名"),
                "入口前缀": (裁.get("入口") or {}).get("前缀"),
                "缺符证": 证,
            }
        entry = 裁["入口址"]
        轨号 = _next(con, "轨")
        con.execute(
            "INSERT INTO 段映轨(轨号,像号,段名,起址,结果文) VALUES(?,?,?,?,?)",
            (轨号, 像号, ".text", entry, "成"),
        )
        谱号 = _next(con, "谱")
        con.execute(
            "INSERT INTO 装载谱(谱号,像号,符数,重定条数) VALUES(?,?,?,?)",
            (谱号, 像号, n_sym, n_rel),
        )
        con.commit()
        return {"ok": True, "像号": 像号, "入口址": entry, "字节长": 字节长}
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def 钉段映轨() -> dict:
    con = connect()
    img = con.execute("SELECT * FROM 映像本 WHERE 态='落' ORDER BY 像号 DESC LIMIT 1").fetchone()
    if not img:
        con.close()
        return {"ok": False, "错码": "无落像"}
    轨号 = _next(con, "轨")
    con.execute(
        "INSERT INTO 段映轨(轨号,像号,段名,起址,结果文) VALUES(?,?,?,?,?)",
        (轨号, img["像号"], ".data", hex(int(img["入口址"], 16) + 0x200), "成"),
    )
    con.commit()
    con.close()
    return {"ok": True, "轨号": 轨号, "像号": img["像号"]}


def 抽装载谱() -> dict:
    con = connect()
    img = con.execute("SELECT * FROM 映像本 WHERE 态='落' ORDER BY 像号 DESC LIMIT 1").fetchone()
    if not img:
        con.close()
        return {"ok": False, "错码": "无落像"}
    n_sym = con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"]
    n_rel = con.execute("SELECT COUNT(*) c FROM 重定位笺 WHERE 态='写'").fetchone()["c"]
    谱号 = _next(con, "谱")
    con.execute(
        "INSERT INTO 装载谱(谱号,像号,符数,重定条数) VALUES(?,?,?,?)",
        (谱号, img["像号"], n_sym, n_rel),
    )
    con.commit()
    con.close()
    return {"ok": True, "谱号": 谱号, "像号": img["像号"]}


def 打半截链票() -> dict:
    con = connect()
    con.execute("UPDATE 元 SET 值='1' WHERE 键='半截脏'")
    img = con.execute("SELECT * FROM 映像本 WHERE 态='落' ORDER BY 像号 DESC LIMIT 1").fetchone()
    if img:
        con.execute("UPDATE 映像本 SET 态='脏' WHERE 像号=?", (img["像号"],))
    con.commit()
    con.close()
    return {"ok": True, "半截脏": True}


# ---------------------------------------------------------------- 04 缺符拒落像 袋接口

def 缺符同屏览() -> dict:
    con = connect()
    try:
        缺闸.ensure_schema(con)
        对 = 缺闸.链核对账(con)
        return {
            "ok": True,
            "对账位": 对["对账位"],
            "行": 对["行"],
            "问题": 对["问题"],
            "同屏": 缺闸.同屏文本(对["行"]),
            "对账文": 缺闸.对账文本(对),
        }
    finally:
        con.close()


def 读缺符证(像号: str | None = None) -> dict:
    con = connect()
    try:
        return {"ok": True, "像号": 像号, "链": 缺闸.读缺符证(con, 像号)}
    finally:
        con.close()


def 导出缺符链() -> dict:
    con = connect()
    try:
        目录 = data_dir() / "缺符链"
        路径 = 缺闸.导出缺符链(con, 目录)
        链 = 缺闸.读缺符证(con)
        return {"ok": True, "路径": str(路径), "证数": len(链), "链": 链}
    finally:
        con.close()


def 补定入口符(符号: str | None = None, 址值: str | None = None) -> dict:
    return 缺闸.补定入口(data_dir() / "linkload.db", 符号=符号, 址值=址值)


def 清缺符残() -> dict:
    return 缺闸.清残回空(data_dir() / "linkload.db", data_dir() / "缺符链")
