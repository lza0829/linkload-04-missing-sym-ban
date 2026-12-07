# -*- coding: utf-8 -*-
"""entry_miss_gate.py — 缺符拒落像 · 入口符未定闸（linkload 04-missing-sym-ban）

== 权威架构（只留一条，禁止两套并行） ==
拦落裁决的**唯一权威**是【符号簿入口定态】：
  按“入口前缀”在符号簿中找到入口符号；该符号必须 态='定' 且 址值 非空，
  才允许映像本待票翻为 态='落'。否则拒落，败方错码钉死：
    · 前缀命中不到任何符号 → 错码 ``前缀入口缺``
    · 命中的入口符号仍 态='未定' 或入口址空栏 → 错码 ``入口符未定``
拒落与缺符证在**同一事务窗口**内落账（失败闭：异常即回滚，不留半证、不假落像）。

缺符证号链（表 ``缺符证`` + 导出 ``缺符链.json``）是拒落的**证据链与对账链**：
  证号 / 像号 / 缺符名 三栏齐备，可翻、可导出、可同屏核对；它只旁听留痕，
  **不参与第二次拦落裁决**。若再挂一套“跟证号链拒落”的并行闸，像态与符定
  必然可能对不上账——本袋明确不做第二条裁决路径。

角色分工：
  映像本 —— 主写（待→落 的唯一状态翻转由本闸执行，条件更新防同票双落）；
  符号簿 —— 旁听（入口定态的唯一事实来源，只读）；
  重定位笺 / 目标匣 —— 旁听（底座链齐判断仍在 app.service，本闸不写）。

料袋：fixtures/entry_miss_ok.json（定态红→补定绿）、
      fixtures/entry_miss_torn.json（半写残件→清残回空）。
邻题料名（封印拒落 / 哈希对拍 等）禁止进入本袋，装载时直接拒收。
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

# ---------------------------------------------------------------- 错码钉死

错码_入口未定 = "入口符未定"
错码_前缀缺 = "前缀入口缺"
错码_像票已落 = "像票已落"
错码_半证 = "缺符证半写"

默认入口前缀 = "_start"

允许料名 = ("entry_miss_ok", "entry_miss_torn")
禁料名片段 = ("封印拒落", "封印", "哈希对拍", "哈希", "seal", "hash", "sha256")

证表 = "缺符证"
链文件 = "缺符链.json"
链日志 = "缺符链.jsonl"


class 闸错误(RuntimeError):
    """缺符闸自身的硬错误（区别于业务拒落：业务拒落返回 ok=False 与钉死错码）。"""


class 料袋错误(闸错误):
    """料袋名/内容不符合本袋约定。"""


# ---------------------------------------------------------------- 建表

BASE_DDL: list[str] = [
    "CREATE TABLE IF NOT EXISTS 元(键 TEXT PRIMARY KEY, 值 TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS 目标匣(
  件号 TEXT PRIMARY KEY, 件名 TEXT, 架构文 TEXT, 态 TEXT
)""",
    """CREATE TABLE IF NOT EXISTS 符号簿(
  符号 TEXT PRIMARY KEY, 名文 TEXT, 件号 TEXT, 址值 TEXT, 态 TEXT
)""",
    """CREATE TABLE IF NOT EXISTS 重定位笺(
  笺号 TEXT PRIMARY KEY, 符号 TEXT, 偏移 TEXT, 态 TEXT
)""",
    """CREATE TABLE IF NOT EXISTS 映像本(
  像号 TEXT PRIMARY KEY, 入口址 TEXT, 字节长 INTEGER, 态 TEXT
)""",
    """CREATE TABLE IF NOT EXISTS 段映轨(
  轨号 TEXT PRIMARY KEY, 像号 TEXT, 段名 TEXT, 起址 TEXT, 结果文 TEXT
)""",
    """CREATE TABLE IF NOT EXISTS 装载谱(
  谱号 TEXT PRIMARY KEY, 像号 TEXT, 符数 INTEGER, 重定条数 INTEGER
)""",
]

GATE_DDL: list[str] = [
    """CREATE TABLE IF NOT EXISTS 缺符证(
  证号 TEXT PRIMARY KEY,
  像号 TEXT NOT NULL,
  缺符名 TEXT NOT NULL,
  入口前缀 TEXT,
  错码 TEXT NOT NULL,
  因由 TEXT,
  时刻 TEXT NOT NULL,
  链序 INTEGER NOT NULL,
  态 TEXT NOT NULL DEFAULT '开',
  核销时刻 TEXT
)""",
    "CREATE INDEX IF NOT EXISTS idx_缺符证_像号 ON 缺符证(像号)",
    "CREATE INDEX IF NOT EXISTS idx_缺符证_链序 ON 缺符证(链序)",
]


def 时刻() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ensure_schema(con: sqlite3.Connection) -> None:
    """幂等建底座表与缺符证表；对已存在的链装库无副作用。

    逐条 execute 而非 executescript——后者会先隐式 COMMIT，破坏“落盘与缺符证
    同窗”的事务边界。
    """
    for stmt in BASE_DDL + GATE_DDL:
        con.execute(stmt)
    for 键, 值 in (("序号", "0"), ("半截脏", "0"), ("下一址", "4096"),
                  ("缺符证序", "0"), ("入口前缀", 默认入口前缀)):
        con.execute(
            "INSERT INTO 元(键,值) VALUES(?,?) ON CONFLICT(键) DO NOTHING",
            (键, 值),
        )


# ---------------------------------------------------------------- 连接

@contextmanager
def 连接(库: str | os.PathLike[str]) -> Iterator[sqlite3.Connection]:
    """普通连接（读/导出/装载）；退出时提交，异常回滚。"""
    路径 = Path(库)
    路径.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(路径), timeout=20)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=20000")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


@contextmanager
def 闸事务(库: str | os.PathLike[str]) -> Iterator[sqlite3.Connection]:
    """立即写事务（BEGIN IMMEDIATE）：真双线程对撞时同票裁决串行、失败闭。"""
    路径 = Path(库)
    路径.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(路径), timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA busy_timeout=30000")
        con.execute("BEGIN IMMEDIATE")
        try:
            yield con
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
    finally:
        con.close()


# ---------------------------------------------------------------- 入口解析（唯一权威事实）

def 取入口前缀(con: sqlite3.Connection, 前缀: str | None = None) -> str:
    if 前缀:
        return 前缀
    row = con.execute("SELECT 值 FROM 元 WHERE 键='入口前缀'").fetchone()
    return (row["值"] if row and row["值"] else 默认入口前缀)


def 解析入口(con: sqlite3.Connection, 前缀: str | None = None) -> dict[str, Any]:
    """按前缀在符号簿定位入口符号，给出唯一裁决依据。只读旁听。"""
    前缀 = 取入口前缀(con, 前缀)
    syms = [dict(r) for r in con.execute("SELECT * FROM 符号簿").fetchall()]
    命中 = [s for s in syms if str(s.get("符号") or "").startswith(前缀)]
    # 精确同名优先，其余按符号名确定性排序（SQL 的 _ 通配不参与，前缀在 Python 侧匹配）
    命中.sort(key=lambda s: (s.get("符号") != 前缀, s.get("符号") or ""))
    if not 命中:
        return {
            "前缀": 前缀, "候选": [], "入口": None,
            "错码": 错码_前缀缺, "缺符名": 前缀, "入口址": "",
        }
    入口 = 命中[0]
    址 = str(入口.get("址值") or "").strip()
    if 入口.get("态") != "定" or not 址:
        return {
            "前缀": 前缀, "候选": 命中, "入口": 入口,
            "错码": 错码_入口未定, "缺符名": str(入口.get("符号") or 前缀),
            "入口址": 址,
        }
    return {
        "前缀": 前缀, "候选": 命中, "入口": 入口,
        "错码": None, "缺符名": str(入口.get("符号")), "入口址": 址,
    }


def _next证号(con: sqlite3.Connection) -> tuple[str, int]:
    row = con.execute("SELECT 值 FROM 元 WHERE 键='缺符证序'").fetchone()
    n = int(row["值"]) if row else 0
    n += 1
    con.execute(
        "INSERT INTO 元(键,值) VALUES('缺符证序',?) "
        "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (str(n),),
    )
    return f"证-{n:04d}", n


def 记缺符证(
    con: sqlite3.Connection,
    *,
    像号: str,
    缺符名: str,
    错码: str,
    前缀: str,
    因由: str = "",
) -> dict[str, Any]:
    """在调用方事务内写一张缺符证；证号链序单调。"""
    证号, 链序 = _next证号(con)
    证 = {
        "证号": 证号,
        "像号": 像号,
        "缺符名": 缺符名,
        "入口前缀": 前缀,
        "错码": 错码,
        "因由": 因由 or f"入口前缀 {前缀!r} 对应符号未定，拒落像 {像号}",
        "时刻": 时刻(),
        "链序": 链序,
        "态": "开",
        "核销时刻": None,
    }
    con.execute(
        "INSERT INTO 缺符证"
        "(证号,像号,缺符名,入口前缀,错码,因由,时刻,链序,态,核销时刻)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)",
        (证["证号"], 证["像号"], 证["缺符名"], 证["入口前缀"], 证["错码"],
         证["因由"], 证["时刻"], 证["链序"], 证["态"], None),
    )
    return 证


# ---------------------------------------------------------------- 唯一拦落裁决

def 裁决落像(
    con: sqlite3.Connection,
    像号: str,
    *,
    字节长: int | None = None,
    前缀: str | None = None,
    因由: str | None = None,
) -> dict[str, Any]:
    """缺符拒落像的唯一裁决点。在调用方事务内执行，不自行提交。

    返回事务内结论：
      拒落：{ok:False, 错码:'入口符未定'|'前缀入口缺', 像号, 像态, 缺符证:{...}, 入口:{...}}
      放行：{ok:True, 像号, 入口址, 本次落定:bool, 核销证:[证号...]}
    """
    ensure_schema(con)
    裁 = 解析入口(con, 前缀)
    img = con.execute("SELECT * FROM 映像本 WHERE 像号=?", (像号,)).fetchone()
    img态 = img["态"] if img else None

    if 裁["错码"] is not None:
        # —— 权威结论：符号簿入口未定 → 拒落。同窗口出证，票保持/补为 待。 ——
        if img is None:
            con.execute(
                "INSERT INTO 映像本(像号,入口址,字节长,态) VALUES(?,?,?,?)",
                (像号, "", int(字节长 or 0), "待"),
            )
            img态 = "待"
        证 = 记缺符证(
            con, 像号=像号, 缺符名=裁["缺符名"], 错码=裁["错码"],
            前缀=裁["前缀"], 因由=因由 or "",
        )
        return {
            "ok": False,
            "错码": 裁["错码"],
            "像号": 像号,
            "像态": img态,
            "入口址": "",
            "缺符证": 证,
            "入口": {
                "前缀": 裁["前缀"],
                "缺符名": 裁["缺符名"],
                "候选数": len(裁["候选"]),
            },
        }

    # —— 权威结论：入口定齐 → 映像本主写，条件更新把 待 翻成 落（防同票双落）。 ——
    址 = 裁["入口址"]
    cur = con.execute(
        "UPDATE 映像本 SET 入口址=?, 字节长=COALESCE(?, 字节长), 态='落' "
        "WHERE 像号=? AND 态='待'",
        (址, 字节长, 像号),
    )
    本次落定 = cur.rowcount == 1
    if cur.rowcount == 0:
        现 = con.execute("SELECT * FROM 映像本 WHERE 像号=?", (像号,)).fetchone()
        if 现 is None:
            con.execute(
                "INSERT INTO 映像本(像号,入口址,字节长,态) VALUES(?,?,?,'落')",
                (像号, 址, int(字节长 or 0)),
            )
            本次落定 = True
        # 已是 落：并发对撞的落败线程，幂等回放，不重复落定。
    闭证 = [
        r["证号"]
        for r in con.execute(
            "SELECT 证号 FROM 缺符证 WHERE 像号=? AND 态='开' ORDER BY 链序",
            (像号,),
        ).fetchall()
    ]
    if 闭证:
        con.execute(
            "UPDATE 缺符证 SET 态='闭', 核销时刻=? WHERE 像号=? AND 态='开'",
            (时刻(), 像号),
        )
    return {
        "ok": True,
        "错码": None,
        "像号": 像号,
        "入口址": 址,
        "本次落定": 本次落定,
        "已先落": not 本次落定,
        "核销证": 闭证,
    }


def 强落(
    库: str | os.PathLike[str],
    像号: str,
    *,
    字节长: int | None = None,
    前缀: str | None = None,
    因由: str | None = None,
) -> dict[str, Any]:
    """独立入口：开 IMMEDIATE 事务跑唯一裁决并提交；异常回滚（失败闭）。"""
    with 闸事务(库) as con:
        return 裁决落像(con, 像号, 字节长=字节长, 前缀=前缀, 因由=因由)


# ---------------------------------------------------------------- 补定（复测转绿）

def 补定入口(
    库: str | os.PathLike[str],
    *,
    符号: str | None = None,
    址值: str | None = None,
) -> dict[str, Any]:
    """把入口前缀命中的符号补定为 定（或显式指定符号/址），供“补定复测”。"""
    with 闸事务(库) as con:
        ensure_schema(con)
        前缀 = 取入口前缀(con)
        if 符号 is None:
            裁 = 解析入口(con, 前缀)
            if 裁["入口"] is None:
                raise 闸错误(f"前缀 {前缀!r} 下无符号可补定（{错码_前缀缺}）")
            符号 = str(裁["入口"]["符号"])
        row = con.execute("SELECT * FROM 符号簿 WHERE 符号=?", (符号,)).fetchone()
        if row is None:
            raise 闸错误(f"补定失败：符号簿无符号 {符号!r}")
        if 址值 is None:
            m = con.execute("SELECT 值 FROM 元 WHERE 键='下一址'").fetchone()
            n = int(m["值"]) if m else 4096
            址值 = hex(n)
            con.execute("UPDATE 元 SET 值=? WHERE 键='下一址'", (str(n + 64),))
        con.execute("UPDATE 符号簿 SET 态='定', 址值=? WHERE 符号=?", (址值, 符号))
        return {"ok": True, "符号": 符号, "址值": 址值, "前缀": 前缀}


# ---------------------------------------------------------------- 缺符证读取 / 导出

def 读缺符证(con: sqlite3.Connection, 像号: str | None = None) -> list[dict[str, Any]]:
    ensure_schema(con)
    if 像号 is None:
        rows = con.execute("SELECT * FROM 缺符证 ORDER BY 链序, 证号").fetchall()
    else:
        rows = con.execute(
            "SELECT * FROM 缺符证 WHERE 像号=? ORDER BY 链序, 证号", (像号,)
        ).fetchall()
    return [dict(r) for r in rows]


def 翻证(库: str | os.PathLike[str], 像号: str | None = None) -> list[dict[str, Any]]:
    with 连接(库) as con:
        return 读缺符证(con, 像号)


def 导出缺符链(con: sqlite3.Connection, 链目录: str | os.PathLike[str]) -> Path:
    """把证号链按链序原子导出为 缺符链.json（tmp + os.replace，防半写）。"""
    ensure_schema(con)
    目录 = Path(链目录)
    目录.mkdir(parents=True, exist_ok=True)
    链 = 读缺符证(con)
    payload = {
        "链名": "缺符证号链",
        "任务": "linkload/04-missing-sym-ban",
        "导出时刻": 时刻(),
        "证数": len(链),
        "链": 链,
    }
    目标 = 目录 / 链文件
    临时 = 目录 / f"{链文件}.tmp-{os.getpid()}-{datetime.now().strftime('%H%M%S%f')}"
    临时.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(临时, 目标)
    return 目标


def 导出链到库旁(库: str | os.PathLike[str], 链目录: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    库 = Path(库)
    目录 = Path(链目录) if 链目录 else 库.parent / "缺符链"
    with 连接(库) as con:
        路径 = 导出缺符链(con, 目录)
        链 = 读缺符证(con)
    return {"ok": True, "路径": str(路径), "证数": len(链), "链": 链}


# ---------------------------------------------------------------- 料袋（seed）

def _校验料名(料: dict[str, Any], 来源名: str) -> None:
    名 = str(料.get("料名") or "")
    low = 名.lower()
    for 禁 in 禁料名片段:
        if 禁.lower() in low:
            raise 料袋错误(f"料袋 {来源名} 料名 {名!r} 含邻题禁名 {禁!r}，禁止进缺符袋")
    if 名 not in 允许料名:
        raise 料袋错误(
            f"料袋 {来源名} 料名 {名!r} 非本袋料；仅允许 {允许料名}。"
            "封印拒落/哈希对拍等邻题料名禁止进本袋。"
        )


def 装载料袋(
    库: str | os.PathLike[str],
    料路径: str | os.PathLike[str],
    *,
    工目录: str | os.PathLike[str] | None = None,
    清库: bool = True,
) -> dict[str, Any]:
    """装载 entry_miss_ok / entry_miss_torn 料袋：建账、播种、铺半写残留。

    seed 约定：入口前缀符号仍 态='未定'（址值空栏），映像本对应票 态='待'（像待落）。
    """
    料路径 = Path(料路径)
    料 = json.loads(料路径.read_text(encoding="utf-8"))
    _校验料名(料, str(料路径))

    库路径 = Path(库)
    库路径.parent.mkdir(parents=True, exist_ok=True)
    工 = Path(工目录) if 工目录 else 库路径.parent
    工.mkdir(parents=True, exist_ok=True)

    with 连接(库路径) as con:
        ensure_schema(con)
        if 清库:
            for t in ("段映轨", "装载谱", 证表, "重定位笺", "映像本", "符号簿", "目标匣"):
                con.execute(f"DELETE FROM {t}")
            con.execute(
                "INSERT INTO 元(键,值) VALUES('缺符证序','0') "
                "ON CONFLICT(键) DO UPDATE SET 值='0'"
            )
        con.execute(
            "INSERT INTO 元(键,值) VALUES('入口前缀',?) "
            "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
            (str(料.get("入口前缀") or 默认入口前缀),),
        )
        件 = 料["目标件"]
        con.execute(
            "INSERT INTO 目标匣(件号,件名,架构文,态) VALUES(?,?,?,?)",
            (件["件号"], 件.get("件名"), 件.get("架构文"), 件.get("态", "入")),
        )
        for s in 料.get("符号", []):
            con.execute(
                "INSERT INTO 符号簿(符号,名文,件号,址值,态) VALUES(?,?,?,?,?)",
                (s["符号"], s.get("名文", s["符号"]), s.get("件号", 件["件号"]),
                 s.get("址值", ""), s.get("态", "未定")),
            )
        for n in 料.get("重定位笺", []):
            con.execute(
                "INSERT INTO 重定位笺(笺号,符号,偏移,态) VALUES(?,?,?,?)",
                (n["笺号"], n["符号"], n.get("偏移", "0x10"), n.get("态", "待")),
            )
        for im in 料.get("映像本", []):
            con.execute(
                "INSERT INTO 映像本(像号,入口址,字节长,态) VALUES(?,?,?,?)",
                (im["像号"], im.get("入口址", ""), int(im.get("字节长", 0)),
                 im.get("态", "待")),
            )

    残件: list[str] = []
    for r in 料.get("半写残留", []) or []:
        rel = Path(str(r["路径"]))
        if rel.is_absolute() or ".." in rel.parts:
            raise 料袋错误(f"半写残留路径越界: {r['路径']!r}")
        p = 工 / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(str(r.get("内容", "")), encoding="utf-8")
        残件.append(str(p))

    return {"ok": True, "料名": 料["料名"], "库": str(库路径),
            "工目录": str(工), "残件": 残件, "料": 料}


# ---------------------------------------------------------------- 半写清残 / 回空

def _证文完整(d: Any) -> bool:
    return isinstance(d, dict) and all(str(d.get(k) or "").strip() for k in ("证号", "像号", "缺符名"))


def 清残回空(
    库: str | os.PathLike[str],
    链目录: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """拉起半写现场后的清残收口：

    1) 删 *.tmp/*.part 等临时残件；
    2) 砍/剔半写的 证-*.json 与 缺符链.jsonl 残行（不完整即废，半证不算证）；
    3) 以 DB 证账为准原子重导 缺符链.json —— 半写未同窗提交时证账为空，链即回空。
    回空后绝不产生假落像（像态是否为 落 由对账/强落另行钉死）。
    """
    库路径 = Path(库)
    目录 = Path(链目录) if 链目录 else 库路径.parent / "缺符链"
    目录.mkdir(parents=True, exist_ok=True)
    清残: list[str] = []
    剔半证: list[str] = []
    砍尾: list[str] = []

    for p in sorted(目录.iterdir()):
        if not p.is_file():
            continue
        if p.suffix in (".tmp", ".part") or p.name.endswith(".半写"):
            p.unlink()
            清残.append(p.name)

    for p in sorted(目录.glob("证-*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            完整 = _证文完整(d)
        except Exception:
            完整 = False
        if not 完整:
            p.unlink()
            剔半证.append(p.name)

    jl = 目录 / 链日志
    if jl.exists():
        raw = jl.read_bytes()
        好行: list[bytes] = []
        for line in raw.splitlines():
            if not line.strip():
                continue
            try:
                d = json.loads(line.decode("utf-8"))
            except Exception:
                continue
            if _证文完整(d):
                好行.append(line)
        新 = b"\n".join(好行) + (b"\n" if 好行 else b"")
        if raw != 新:
            if 好行:
                jl.write_bytes(新)
                砍尾.append(jl.name)
            else:
                jl.unlink()
                清残.append(jl.name)

    with 连接(库路径) as con:
        ensure_schema(con)
        证 = 读缺符证(con)
        路径 = 导出缺符链(con, 目录)

    return {
        "ok": True,
        "链目录": str(目录),
        "清残": 清残,
        "剔半证": 剔半证,
        "砍尾": 砍尾,
        "有效证数": len(证),
        "链态": "空" if not 证 else "链",
        "链文件": str(路径),
    }


# ---------------------------------------------------------------- 同屏与对账

def 缺符同屏(con: sqlite3.Connection) -> list[dict[str, Any]]:
    """链核位列：像号、缺符证有无（证号/缺符名）、入口符定、像态 —— 同屏一行。"""
    ensure_schema(con)
    前缀 = 取入口前缀(con)
    裁 = 解析入口(con, 前缀)
    入口符号 = 裁["入口"]
    入口定 = 裁["错码"] is None

    imgs = [dict(r) for r in con.execute("SELECT * FROM 映像本 ORDER BY 像号").fetchall()]
    certs = 读缺符证(con)
    by_img: dict[str, list[dict[str, Any]]] = {}
    for c in certs:
        by_img.setdefault(c["像号"], []).append(c)

    rows: list[dict[str, Any]] = []
    for im in imgs:
        像号 = im["像号"]
        cs = by_img.get(像号, [])
        开 = [c for c in cs if c.get("态") == "开"]
        最新 = (开 or cs)[-1] if (开 or cs) else None
        if 最新 is not None:
            缺符名 = 最新["缺符名"]
            证号 = 最新["证号"]
        elif not 入口定 and 入口符号 is not None:
            缺符名 = str(入口符号["符号"])
            证号 = ""
        elif 裁["错码"] == 错码_前缀缺:
            缺符名 = 前缀
            证号 = ""
        else:
            缺符名 = ""
            证号 = ""
        rows.append({
            "像号": 像号,
            "入口址": str(im.get("入口址") or ""),
            "像态": im.get("态") or "",
            "入口前缀": 前缀,
            "入口符名": str(入口符号["符号"]) if 入口符号 else "",
            "入口符定": "是" if 入口定 else "否",
            "入口错码": 裁["错码"] or "",
            "缺符证有无": "有" if cs else "无",
            "证号": 证号,
            "缺符名": 缺符名,
            "开证数": len(开),
            "证数": len(cs),
        })
    return rows


def 链核对账(con: sqlite3.Connection) -> dict[str, Any]:
    """像态 × 符定 × 证链 的对账：任何拧花/串票/半证都判 错 并列明。"""
    ensure_schema(con)
    rows = 缺符同屏(con)
    裁 = 解析入口(con)
    问题: list[dict[str, Any]] = []

    for r in rows:
        if r["像态"] == "落":
            if r["入口符定"] != "是":
                码 = r["入口错码"] or 裁["错码"] or 错码_入口未定
                问题.append({
                    "像号": r["像号"], "证号": r["证号"], "错码": 码,
                    "说明": f"映像本 {r['像号']} 已点成落态，但入口符号 "
                            f"{r['入口符名'] or r['入口前缀']} 仍未定；"
                            f"入口址空栏与像态拧花（无证/符未定却落像即错）",
                })
            elif not r["入口址"]:
                问题.append({
                    "像号": r["像号"], "证号": r["证号"], "错码": "落像入口址空栏",
                    "说明": f"{r['像号']} 态为落但入口址为空栏",
                })

    像号集 = {r["像号"] for r in rows}
    for c in 读缺符证(con):
        if c["像号"] not in 像号集:
            问题.append({
                "像号": c["像号"], "证号": c["证号"], "错码": "证挂无像",
                "说明": f"缺符证 {c['证号']} 挂在不存在的像号 {c['像号']} 上；邻像票禁串",
            })
        if not _证文完整(c):
            问题.append({
                "像号": c.get("像号", ""), "证号": c.get("证号", ""),
                "错码": 错码_半证, "说明": "缺符证三栏不全（半证）",
            })

    return {"对账位": "平" if not 问题 else "错", "行": rows, "问题": 问题}


# ---------------------------------------------------------------- 文本同屏 / 水位

def _显示宽(s: str) -> int:
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in str(s))


def _pad(s: Any, 宽: int) -> str:
    s = str(s if s is not None else "")
    return s + " " * max(0, 宽 - _显示宽(s))


同屏列 = ("像号", "像态", "入口符定", "入口符名", "入口址", "缺符证有无", "证号", "缺符名")


def 同屏文本(rows: list[dict[str, Any]]) -> str:
    """把“缺符号与像号同屏”渲染成等宽文本表（终端/脚本/测试输出共用）。"""
    表头 = {
        "像号": "像号", "像态": "像态", "入口符定": "符定", "入口符名": "入口符",
        "入口址": "入口址", "缺符证有无": "缺符证", "证号": "证号", "缺符名": "缺符名",
    }
    widths = {k: _显示宽(表头[k]) for k in 同屏列}
    for r in rows:
        for k in 同屏列:
            widths[k] = max(widths[k], _显示宽(r.get(k, "")))
    线 = " | ".join(_pad(表头[k], widths[k]) for k in 同屏列)
    隔 = "-+-".join("-" * widths[k] for k in 同屏列)
    out = [线, 隔]
    for r in rows:
        out.append(" | ".join(_pad(r.get(k, ""), widths[k]) for k in 同屏列))
    return "\n".join(out)


def 水位(库: str | os.PathLike[str]) -> dict[str, int]:
    """04 水位：底座六道计数 + 缺符证账。"""
    with 连接(库) as con:
        ensure_schema(con)
        return {
            "件入": con.execute("SELECT COUNT(*) c FROM 目标匣 WHERE 态 IN ('入','并')").fetchone()["c"],
            "符定": con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"],
            "笺写": con.execute("SELECT COUNT(*) c FROM 重定位笺 WHERE 态='写'").fetchone()["c"],
            "像落": con.execute("SELECT COUNT(*) c FROM 映像本 WHERE 态='落'").fetchone()["c"],
            "像待": con.execute("SELECT COUNT(*) c FROM 映像本 WHERE 态='待'").fetchone()["c"],
            "缺符证": con.execute(f"SELECT COUNT(*) c FROM {证表}").fetchone()["c"],
            "开证": con.execute(f"SELECT COUNT(*) c FROM {证表} WHERE 态='开'").fetchone()["c"],
        }


def 对账文本(对账: dict[str, Any]) -> str:
    头 = f"缺符链对账：{对账['对账位']}"
    if 对账["问题"]:
        body = "\n".join(
            f"  [{p['错码']}] 像号={p['像号']} 证号={p.get('证号','')} — {p['说明']}"
            for p in 对账["问题"]
        )
        return 头 + "\n" + body
    return 头 + "（像态与符定、证链对得上账）"


__all__ = [
    "错码_入口未定", "错码_前缀缺", "错码_像票已落", "错码_半证", "默认入口前缀",
    "闸错误", "料袋错误", "ensure_schema", "连接", "闸事务", "时刻",
    "取入口前缀", "解析入口", "记缺符证", "裁决落像", "强落", "补定入口",
    "读缺符证", "翻证", "导出缺符链", "导出链到库旁", "装载料袋", "清残回空",
    "缺符同屏", "链核对账", "同屏文本", "水位", "对账文本",
]
