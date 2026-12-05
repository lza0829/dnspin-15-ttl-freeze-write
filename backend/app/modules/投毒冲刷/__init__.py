"""投毒冲刷作用域（poison flush scope）。

权威轴唯一选择：**区目录侧记账**。
  - 区目录（区目录）是作用域权威：冲刷必须携带在册区号与精确名键；
  - 区声明 + 冲刷条是区目录侧的记账凭证，条含「区号 / 名键 / 条号」；
  - 缓存格只按 (区号, 名键) 谓词清活，**不在格上贴条、不以格上条号定作用域**
    （缓存格侧贴条为被否决的第二轴；双轴并行即错）。

铁律：
  1. 冲刷范围钉死——只清声明区目标键；邻区同名键必须仍活（本清邻活）。
  2. 冲刷条与区声明、缓存清格、命中账/旁听账在同一事务窗口，一窗同进退；
     半写故障整窗回滚，不留残条、残声明、残账。
  3. 无条却扫邻区键即错：错码 ``错码冲刷越区``；前缀/通配毒刷是旁路攻击，
     冲刷入口一律拒绝。
  4. 点名冲刷（按名键）与全区清空（按区号）是两条分键入口、两张账，不得互顶。
  5. 命中账只记声明区实际清掉的格；邻区被扫不得记成本区成功；
     旁路（全局同名键 / 前缀毒刷）的清计数不进毒刷水位。

与既有链的边界：本模块的冲刷清格把格态置为 ``冲清``；TTL 扫废置 ``废``，
跨区改写是另一条链——三者不是一条链。
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from app.modules import 析钉栈

# ---------------------------------------------------------------------------
# 常量与错码
# ---------------------------------------------------------------------------

权威轴 = "区目录侧记账"
备选轴_缓存格贴条 = "缓存格侧贴条"  # 被否决的轴，仅用于核对位显式证伪

错码_越区 = "错码冲刷越区"
错码_条缺 = "错码冲刷条缺失"
错码_条撕 = "错码冲刷条已撕"
错码_条冲突 = "错码冲刷条冲突"
错码_参数 = "错码冲刷参数"
错码_双轴 = "错码冲刷双轴"
错码_无条 = "错码冲刷无条"

本区 = "Q01"
邻区 = "Q02"
点名键 = "P1"
诱饵键 = "P2"

# 冲刷清格后的格态（与 TTL 扫废的「废」区分链）
态_冲清 = "冲清"
态_活 = "活"
条_在条 = "在条"
条_已撕 = "已撕"
区_在册 = "在册"


class 冲刷错误(Exception):
    """冲刷域错误基类，携带稳定错码。"""

    def __init__(self, 详情: str, 错码: str = 错码_参数):
        super().__init__(详情)
        self.错码 = 错码
        self.详情 = 详情


class 冲刷越区(冲刷错误):
    """作用域越界：无区、区号不在册、通配/前缀点名、无条扫邻区。"""

    def __init__(self, 详情: str, 错码: str = 错码_越区):
        super().__init__(详情, 错码)


class 冲刷拒绝(冲刷错误):
    """凭证状态拒绝（撕条重放、条缺失等）。"""


class 冲刷参数(冲刷错误):
    """入口参数形状不合法（空名键等）。"""

    def __init__(self, 详情: str):
        super().__init__(详情, 错码=错码_参数)


class 冲刷冲突(冲刷错误):
    """条号/声明号冲突（同条对撞的落败侧）。"""


class 冲刷半写(冲刷错误):
    """故障注入：模拟冲刷窗口半写，入口必须整窗回滚。"""

    def __init__(self, 详情: str = "注入半写故障"):
        super().__init__(详情, 错码="错码冲刷半写")


# ---------------------------------------------------------------------------
# 夹具文件
# ---------------------------------------------------------------------------

def 夹具目录() -> Path:
    环境 = os.environ.get("预置目录")
    if 环境:
        return Path(环境)
    # 本文件：<repo>/backend/app/modules/投毒冲刷/__init__.py → 上四级 = repo
    return Path(__file__).resolve().parents[4] / "fixtures"


def 加载毒刷夹具(夹具名: str) -> dict[str, Any]:
    """读取 fixtures/<夹具名>.json（poison_flush_ok / poison_flush_torn）。"""
    路径 = 夹具目录() / f"{夹具名}.json"
    with 路径.open("r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# DDL 与迁移
# ---------------------------------------------------------------------------

DDL = """
CREATE TABLE IF NOT EXISTS 区目录 (
  区号 TEXT PRIMARY KEY,
  区名 TEXT NOT NULL,
  态 TEXT NOT NULL DEFAULT '在册',
  建时 REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS 区声明 (
  声明号 TEXT PRIMARY KEY,
  条号 TEXT NOT NULL UNIQUE,
  区号 TEXT NOT NULL,
  名键 TEXT NOT NULL,
  作用域 TEXT NOT NULL,
  态 TEXT NOT NULL DEFAULT '有效',
  声明时 REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS 冲刷条 (
  条号 TEXT PRIMARY KEY,
  声明号 TEXT NOT NULL,
  区号 TEXT NOT NULL,
  名键 TEXT NOT NULL,
  清正 INTEGER NOT NULL DEFAULT 0,
  清负 INTEGER NOT NULL DEFAULT 0,
  账行 INTEGER NOT NULL DEFAULT 0,
  态 TEXT NOT NULL DEFAULT '在条',
  窗号 TEXT NOT NULL,
  冲刷时 REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS 冲刷旁听账 (
  听号 TEXT PRIMARY KEY,
  条号 TEXT NOT NULL,
  旁听位 TEXT NOT NULL,
  区号 TEXT NOT NULL,
  名键 TEXT NOT NULL,
  所见 TEXT NOT NULL,
  判语 TEXT NOT NULL,
  时 REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS 区清空账 (
  清号 TEXT PRIMARY KEY,
  区号 TEXT NOT NULL,
  清正 INTEGER NOT NULL,
  清负 INTEGER NOT NULL,
  态 TEXT NOT NULL,
  时 REAL NOT NULL
);
"""

# 既有底座表补「区号」维度（旧行落到 Q00，不影响主链）。
补列 = {
    "正缓存格": [("区号", "TEXT NOT NULL DEFAULT 'Q00'")],
    "负缓存格": [("区号", "TEXT NOT NULL DEFAULT 'Q00'")],
    "问询池": [("区号", "TEXT NOT NULL DEFAULT ''")],
    "命中账": [("区号", "TEXT NOT NULL DEFAULT ''"), ("条号", "TEXT NOT NULL DEFAULT ''")],
}


def _表有列(c, 表: str, 列: str) -> bool:
    return any(r["name"] == 列 for r in c.execute(f"PRAGMA table_info({表})").fetchall())


def 初始化(c) -> None:
    """建表 + 补列迁移；幂等。会顺带确保底座表存在。"""
    析钉栈.初始化(c)
    c.executescript(DDL)
    for 表, 列定义 in 补列.items():
        for 列, 定义 in 列定义:
            if not _表有列(c, 表, 列):
                c.execute(f"ALTER TABLE {表} ADD COLUMN {列} {定义}")
    c.commit()


def 开连接(库路径: str | Path) -> sqlite3.Connection:
    """脚本/对撞用连接：Row 工厂 + 忙等 + 外键。"""
    c = sqlite3.connect(str(库路径), timeout=10.0)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    c.execute("PRAGMA busy_timeout = 8000")
    return c


def _now() -> float:
    return time.time()


def _造条号(区号: str, 名键: str) -> str:
    # 条号本身即含「条 / 区号 / 名键 / 序号」，满足条三要素可肉眼核对。
    return f"条-{区号}-{名键}-{int(_now() * 1000)}-{uuid.uuid4().hex[:6]}"


def _是通配形状(名键: str) -> bool:
    return any(ch in 名键 for ch in ("%", "_", "*", "?"))


# ---------------------------------------------------------------------------
# 场景播种（夹具驱动）
# ---------------------------------------------------------------------------

def 默认毒刷夹具() -> dict[str, Any]:
    return {
        "夹具名": "poison_flush_ok",
        "本区": {"区号": 本区, "区名": "本区"},
        "邻区": {"区号": 邻区, "区名": "邻区"},
        "名键": 点名键,
        "诱饵键": 诱饵键,
        "格": [
            {"区号": 本区, "侧": "正", "名键": 点名键, "格号": f"正-{本区}-{点名键}", "态": 态_活},
            {"区号": 本区, "侧": "负", "名键": 点名键, "格号": f"负-{本区}-{点名键}", "态": 态_活},
            {"区号": 邻区, "侧": "正", "名键": 点名键, "格号": f"正-{邻区}-{点名键}", "态": 态_活},
            {"区号": 邻区, "侧": "负", "名键": 点名键, "格号": f"负-{邻区}-{点名键}", "态": 态_活},
            {"区号": 本区, "侧": "正", "名键": 诱饵键, "格号": f"正-{本区}-{诱饵键}", "态": 态_活},
        ],
        "问询": [
            {"区号": 本区, "名键": 点名键, "问号": f"问-{本区}-P1"},
            {"区号": 邻区, "名键": 点名键, "问号": f"问-{邻区}-P1"},
        ],
    }


def 播种毒刷场景(c, 夹具: dict[str, Any] | str | None = None) -> dict[str, Any]:
    """seed：区目录两 区 + 本区/邻区同名键 P1 的正负活格 + 诱饵键。

    夹具可传 dict、夹具名（poison_flush_ok / poison_flush_torn）或 None（默认正夹具）。
    """
    if 夹具 is None:
        spec = 默认毒刷夹具()
    elif isinstance(夹具, str):
        spec = 加载毒刷夹具(夹具)
    else:
        spec = 夹具

    ts = _now()
    for 区 in (spec["本区"], spec["邻区"]):
        c.execute(
            "INSERT INTO 区目录(区号,区名,态,建时) VALUES(?,?,?,?) "
            "ON CONFLICT(区号) DO UPDATE SET 区名=excluded.区名, 态='在册'",
            (区["区号"], 区["区名"], 区_在册, ts),
        )
    for g in spec.get("格", []):
        表 = "正缓存格" if g["侧"] == "正" else "负缓存格"
        if g["侧"] == "正":
            c.execute(
                f"INSERT OR REPLACE INTO {表}(格号,名键,应答摘要,TTL秒,入时,态,区号) "
                "VALUES(?,?,?,?,?,?,?)",
                (g["格号"], g["名键"], f"摘要-{g['区号']}-{g['名键']}-正", 3600, ts, g.get("态", 态_活), g["区号"]),
            )
        else:
            c.execute(
                f"INSERT OR REPLACE INTO {表}(格号,名键,拒因,TTL秒,入时,态,区号) "
                "VALUES(?,?,?,?,?,?,?)",
                (g["格号"], g["名键"], f"毒刷预置负格-{g['区号']}", 3600, ts, g.get("态", 态_活), g["区号"]),
            )
    for q in spec.get("问询", []):
        c.execute(
            "INSERT OR REPLACE INTO 问询池(问号,名键,态,入时,区号) VALUES(?,?,?,?,?)",
            (q["问号"], q["名键"], "待", ts, q["区号"]),
        )
    c.commit()
    return spec


# ---------------------------------------------------------------------------
# 核心入口：点名投毒冲刷（唯一官方冲刷入口）
# ---------------------------------------------------------------------------

def _条回执(c, 条行: sqlite3.Row, *, 幂等: bool = False) -> dict[str, Any]:
    邻活正 = c.execute(
        "SELECT COUNT(*) FROM 正缓存格 WHERE 名键=? AND 区号<>? AND 态=?",
        (条行["名键"], 条行["区号"], 态_活),
    ).fetchone()[0]
    邻活负 = c.execute(
        "SELECT COUNT(*) FROM 负缓存格 WHERE 名键=? AND 区号<>? AND 态=?",
        (条行["名键"], 条行["区号"], 态_活),
    ).fetchone()[0]
    return {
        "ok": True,
        "权威轴": 权威轴,
        "幂等": 幂等,
        "条号": 条行["条号"],
        "声明号": 条行["声明号"],
        "窗号": 条行["窗号"],
        "区号": 条行["区号"],
        "名键": 条行["名键"],
        "清正": 条行["清正"],
        "清负": 条行["清负"],
        "账行": 条行["账行"],
        "条态": 条行["态"],
        "邻区活": 邻活正 + 邻活负,
        "邻仍活": (邻活正 + 邻活负) > 0,
    }


def 冲刷入口(
    c,
    区号: str,
    名键: str,
    *,
    条号: str | None = None,
    故障点: str | None = None,
    窗中钩子=None,
) -> dict[str, Any]:
    """点名键投毒冲刷的唯一官方入口。

    所有写操作（区声明、冲刷条、两侧清格、命中账、旁听账）在同一事务窗口；
    任一故障整窗回滚。故障点仅用于半写演练：``"条已写"`` / ``"清正后"``。
    """
    # ---- 窗前校验：形状与区声明权威 ----
    if not isinstance(区号, str) or not 区号.strip():
        raise 冲刷越区("冲刷入口必须携带在册声明区号；无区点名=作用域空桩，按错码冲刷越区拒绝")
    区号 = 区号.strip()
    if not isinstance(名键, str) or not 名键.strip():
        raise 冲刷参数("名键不能为空")
    名键 = 名键.strip()
    if _是通配形状(名键):
        raise 冲刷越区(
            f"通配/前缀点名 {名键!r} 会扫到声明区外目标（前缀毒刷）；冲刷只钉精确名键",
        )
    区行 = c.execute("SELECT * FROM 区目录 WHERE 区号=?", (区号,)).fetchone()
    if 区行 is None:
        raise 冲刷越区(f"声明区号 {区号!r} 不在区目录：无区声明不得开冲刷窗")
    if 区行["态"] != 区_在册:
        raise 冲刷越区(f"声明区号 {区号!r} 状态为 {区行['态']}，非在册不可冲刷")

    # ---- 同条号重放 / 撕条拦截 ----
    if 条号 is not None:
        旧条 = c.execute("SELECT * FROM 冲刷条 WHERE 条号=?", (条号,)).fetchone()
        if 旧条 is not None:
            if 旧条["态"] == 条_已撕:
                raise 冲刷拒绝(
                    f"冲刷条 {条号} 已撕：原条凭证失效，撕条后同条再冲判红（须另开新声明新条）",
                    错码=错码_条撕,
                )
            if 旧条["区号"] == 区号 and 旧条["名键"] == 名键:
                return _条回执(c, 旧条, 幂等=True)
            raise 冲刷冲突(
                f"条号 {条号} 已绑定 {旧条['区号']}/{旧条['名键']}，不得改挂",
                错码=错码_条冲突,
            )
        旧声明 = c.execute("SELECT 声明号,态 FROM 区声明 WHERE 条号=?", (条号,)).fetchone()
        if 旧声明 is not None:
            # 条已被撕走（删除）但区声明墓碑仍在：同条号凭证缺失，不得借号重冲
            raise 冲刷拒绝(
                f"冲刷条 {条号} 已被撕走（条缺失，区声明墓碑在），同条再冲判红",
                错码=错码_条缺,
            )

    ts = _now()
    窗号 = f"窗-{uuid.uuid4().hex[:10]}"
    条号 = 条号 or _造条号(区号, 名键)
    声明号 = f"声明-{条号}"

    try:
        # 1) 区声明（与条同事务）
        c.execute(
            "INSERT INTO 区声明(声明号,条号,区号,名键,作用域,态,声明时) VALUES(?,?,?,?,?,?,?)",
            (声明号, 条号, 区号, 名键, "声明区单键", "有效", ts),
        )
        # 2) 冲刷条（区目录侧记账凭证；条含区号/名键/条号）
        c.execute(
            "INSERT INTO 冲刷条(条号,声明号,区号,名键,清正,清负,账行,态,窗号,冲刷时) "
            "VALUES(?,?,?,?,0,0,0,?,?,?)",
            (条号, 声明号, 区号, 名键, 条_在条, 窗号, ts),
        )
        if 故障点 == "条已写":
            raise 冲刷半写("注入半写：区声明与冲刷条已落库，清格/账本/提交未做")
        if callable(窗中钩子):
            窗中钩子("条已写")

        # 3) 钉死作用域清格：先取本窗实际命中的活格，再按 (区号,名键) 清
        正格 = [r["格号"] for r in c.execute(
            "SELECT 格号 FROM 正缓存格 WHERE 区号=? AND 名键=? AND 态=?",
            (区号, 名键, 态_活),
        ).fetchall()]
        负格 = [r["格号"] for r in c.execute(
            "SELECT 格号 FROM 负缓存格 WHERE 区号=? AND 名键=? AND 态=?",
            (区号, 名键, 态_活),
        ).fetchall()]
        c.execute(
            "UPDATE 正缓存格 SET 态=? WHERE 区号=? AND 名键=? AND 态=?",
            (态_冲清, 区号, 名键, 态_活),
        )
        c.execute(
            "UPDATE 负缓存格 SET 态=? WHERE 区号=? AND 名键=? AND 态=?",
            (态_冲清, 区号, 名键, 态_活),
        )
        if 故障点 == "清正后":
            raise 冲刷半写("注入半写：正格已清，负格/账本/提交未做")

        # 4) 命中账：只为本声明区实际清掉的格记账（邻区一格不记）
        账行 = 0
        for 格号 in 正格:
            c.execute(
                "INSERT INTO 命中账(账号,问号,名键,命中态,时,区号,条号) VALUES(?,?,?,?,?,?,?)",
                (f"账-冲-{条号}-{格号}", f"冲-{条号}", 名键, "冲刷清格", ts, 区号, 条号),
            )
            账行 += 1
        for 格号 in 负格:
            c.execute(
                "INSERT INTO 命中账(账号,问号,名键,命中态,时,区号,条号) VALUES(?,?,?,?,?,?,?)",
                (f"账-冲-{条号}-{格号}", f"冲-{条号}", 名键, "冲刷清格", ts, 区号, 条号),
            )
            账行 += 1

        # 5) 回写条计数
        c.execute(
            "UPDATE 冲刷条 SET 清正=?, 清负=?, 账行=? WHERE 条号=?",
            (len(正格), len(负格), 账行, 条号),
        )

        # 6) 旁听账：区目录 / 缓存两侧 / 权威源 / 问询池 / 命中账 同位留痕（同事务）
        邻活正 = c.execute(
            "SELECT COUNT(*) FROM 正缓存格 WHERE 名键=? AND 区号<>? AND 态=?",
            (名键, 区号, 态_活),
        ).fetchone()[0]
        邻活负 = c.execute(
            "SELECT COUNT(*) FROM 负缓存格 WHERE 名键=? AND 区号<>? AND 态=?",
            (名键, 区号, 态_活),
        ).fetchone()[0]
        权威开 = c.execute("SELECT COUNT(*) FROM 权威源 WHERE 态='开'").fetchone()[0]
        问询数 = c.execute(
            "SELECT COUNT(*) FROM 问询池 WHERE 名键=? AND 区号=?", (名键, 区号),
        ).fetchone()[0]
        越账 = c.execute(
            "SELECT COUNT(*) FROM 命中账 WHERE 条号=? AND 区号<>?", (条号, 区号),
        ).fetchone()[0]
        旁听 = [
            ("区目录", f"区号{区号}在册；区声明{声明号}与条{条号}同窗挂账", "齐"),
            ("缓存两侧", f"本区正清{len(正格)}负清{len(负格)}；同名键邻区活 正{邻活正}/负{邻活负}", "齐" if (邻活正 + 邻活负) >= 0 else "红"),
            ("权威源", f"权威源开 {权威开} 个；冲刷不触权威链", "齐" if 权威开 > 0 else "红"),
            ("问询池", f"声明区 {名键} 问询留痕 {问询数} 条", "齐"),
            ("命中账", f"本条账行 {账行}；跨区账行 {越账}", "齐" if 越账 == 0 else "红"),
        ]
        for 位, 所见, 判语 in 旁听:
            c.execute(
                "INSERT INTO 冲刷旁听账(听号,条号,旁听位,区号,名键,所见,判语,时) VALUES(?,?,?,?,?,?,?,?)",
                (f"听-{条号}-{位}", 条号, 位, 区号, 名键, 所见, 判语, ts),
            )

        c.commit()
    except 冲刷错误:
        c.rollback()
        raise
    except sqlite3.IntegrityError as e:
        c.rollback()
        raise 冲刷冲突(f"冲刷窗约束冲突（多为同条号对撞落败）：{e}", 错码=错码_条冲突) from e
    except sqlite3.Error as e:  # pragma: no cover - 防御
        c.rollback()
        raise 冲刷错误(f"冲刷窗数据库错误：{e}", 错码="错码冲刷库错") from e

    条行 = c.execute("SELECT * FROM 冲刷条 WHERE 条号=?", (条号,)).fetchone()
    return _条回执(c, 条行, 幂等=False)


# ---------------------------------------------------------------------------
# 撕条
# ---------------------------------------------------------------------------

def 撕条(c, 条号: str, *, 移除: bool = False) -> dict[str, Any]:
    """撕毁冲刷条：默认置「已撕」留墓碑；移除=True 则删条（模拟条被撕走）。"""
    行 = c.execute("SELECT * FROM 冲刷条 WHERE 条号=?", (条号,)).fetchone()
    if 行 is None:
        raise 冲刷拒绝(f"无冲刷条 {条号}，无条可撕", 错码=错码_条缺)
    if 移除:
        c.execute("DELETE FROM 冲刷条 WHERE 条号=?", (条号,))
        c.execute("UPDATE 区声明 SET 态='已撕' WHERE 条号=?", (条号,))
        态 = "已撕移除"
    else:
        c.execute("UPDATE 冲刷条 SET 态=? WHERE 条号=?", (条_已撕, 条号))
        c.execute("UPDATE 区声明 SET 态='已撕' WHERE 条号=?", (条号,))
        态 = 条_已撕
    c.commit()
    return {"ok": True, "条号": 条号, "态": 态, "移除": 移除}


# ---------------------------------------------------------------------------
# 核对 / 对拍 / 样张
# ---------------------------------------------------------------------------

def 作用域对拍(c, 区号: str, 名键: str) -> dict[str, Any]:
    """正负缓存格页对拍：本区已清 / 邻区仍活。"""
    本正 = c.execute(
        "SELECT COUNT(*) FROM 正缓存格 WHERE 区号=? AND 名键=? AND 态=?", (区号, 名键, 态_活),
    ).fetchone()[0]
    本负 = c.execute(
        "SELECT COUNT(*) FROM 负缓存格 WHERE 区号=? AND 名键=? AND 态=?", (区号, 名键, 态_活),
    ).fetchone()[0]
    邻区 = []
    for r in c.execute("SELECT 区号,区名,态 FROM 区目录 WHERE 区号<>? ORDER BY 区号", (区号,)).fetchall():
        正活 = c.execute(
            "SELECT COUNT(*) FROM 正缓存格 WHERE 区号=? AND 名键=? AND 态=?",
            (r["区号"], 名键, 态_活),
        ).fetchone()[0]
        负活 = c.execute(
            "SELECT COUNT(*) FROM 负缓存格 WHERE 区号=? AND 名键=? AND 态=?",
            (r["区号"], 名键, 态_活),
        ).fetchone()[0]
        邻区.append({
            "区号": r["区号"], "区名": r["区名"], "区态": r["态"],
            "正活": 正活, "负活": 负活, "仍活": (正活 + 负活) > 0,
        })
    return {
        "区号": 区号,
        "名键": 名键,
        "本区正活": 本正,
        "本区负活": 本负,
        "本区已清": (本正 + 本负) == 0,
        "邻区": 邻区,
        "邻仍活": any(x["仍活"] for x in 邻区),
    }


def 缓存格是否贴条(c) -> bool:
    """证伪第二轴：缓存格表不得出现条号贴条列。"""
    for 表 in ("正缓存格", "负缓存格"):
        cols = {r["name"] for r in c.execute(f"PRAGMA table_info({表})").fetchall()}
        if any("条号" in col or "贴条" in col for col in cols):
            return True
    return False


def 旁听核对(c, 条号: str) -> dict[str, Any]:
    """单条冲刷的核对位：交区号、名键、冲刷条有无、本清邻活与各路旁听。"""
    违规: list[dict[str, str]] = []
    条 = c.execute("SELECT * FROM 冲刷条 WHERE 条号=?", (条号,)).fetchone()
    if 条 is None:
        return {
            "核对位": "红", "错码": 错码_条缺, "条号": 条号,
            "冲刷条有无": False, "本区已清": False, "邻仍活": False,
            "权威轴": 权威轴, "违规": [{"位": "冲刷条", "错码": 错码_条缺, "详情": "条栏空：查无此条"}],
        }

    区号, 名键 = 条["区号"], 条["名键"]
    if not (条号 and 区号 and 名键):
        违规.append({"位": "冲刷条", "错码": 错码_参数, "详情": "条三要素（条号/区号/名键）不齐"})

    区行 = c.execute("SELECT * FROM 区目录 WHERE 区号=?", (区号,)).fetchone()
    if 区行 is None:
        违规.append({"位": "区目录", "错码": 错码_越区, "详情": f"条上区号 {区号} 不在区目录"})
    elif 区行["态"] != 区_在册:
        违规.append({"位": "区目录", "错码": 错码_越区, "详情": f"区 {区号} 非在册（{区行['态']}）"})

    声明 = c.execute("SELECT * FROM 区声明 WHERE 条号=?", (条号,)).fetchone()
    if 声明 is None or 声明["区号"] != 区号 or 声明["名键"] != 名键:
        违规.append({"位": "区声明", "错码": 错码_条缺, "详情": "条与区声明未同事务挂接或键区不符"})

    if 条["态"] == 条_已撕:
        违规.append({"位": "冲刷条", "错码": 错码_条撕, "详情": "冲刷条已撕，凭证链断裂"})

    拍 = 作用域对拍(c, 区号, 名键)
    if not 拍["本区已清"]:
        违规.append({"位": "缓存两侧", "错码": "错码冲刷未清", "详情": f"声明区仍有活格 正{拍['本区正活']}/负{拍['本区负活']}"})

    越账 = c.execute(
        "SELECT COUNT(*) FROM 命中账 WHERE 条号=? AND (区号<>? OR 名键<>?)",
        (条号, 区号, 名键),
    ).fetchone()[0]
    if 越账:
        违规.append({"位": "命中账", "错码": 错码_越区, "详情": f"本条约 {越账} 行记到声明区/名键之外"})

    权威开 = c.execute("SELECT COUNT(*) FROM 权威源 WHERE 态='开'").fetchone()[0]
    if 权威开 == 0:
        违规.append({"位": "权威源", "错码": "错码权威闭", "详情": "无开态权威源旁听"})

    if 缓存格是否贴条(c):
        违规.append({"位": "权威轴", "错码": 错码_双轴, "详情": "缓存格侧出现贴条列，双轴并行即错"})

    判语 = "通过" if not 违规 else "红"
    return {
        "核对位": 判语,
        "错码": 违规[0]["错码"] if 违规 else None,
        "条号": 条号,
        "区号": 区号,
        "名键": 名键,
        "冲刷条有无": True,
        "条态": 条["态"],
        "权威轴": 权威轴,
        "缓存格贴条轴": 缓存格是否贴条(c),
        "本区已清": 拍["本区已清"],
        "本区正活": 拍["本区正活"],
        "本区负活": 拍["本区负活"],
        "邻仍活": 拍["邻仍活"],
        "邻区": 拍["邻区"],
        "权威开": 权威开,
        "命中账跨区行": 越账,
        "违规": 违规,
    }


def 审计无条越区(c) -> dict[str, Any]:
    """扫描冲刷链痕迹（态='冲清'）中「无条覆盖」的 (区号,名键)。

    无条却扫邻区同名键 → 错码冲刷越区（作用域空桩/旁路毒刷的决定性证据）。
    """
    痕迹 = c.execute(
        """
        SELECT 区号, 名键, COUNT(*) AS 格数
        FROM (
            SELECT 区号, 名键 FROM 正缓存格 WHERE 态=?
            UNION ALL
            SELECT 区号, 名键 FROM 负缓存格 WHERE 态=?
        )
        GROUP BY 区号, 名键
        """,
        (态_冲清, 态_冲清),
    ).fetchall()
    违规: list[dict[str, Any]] = []
    for r in 痕迹:
        有条 = c.execute(
            "SELECT COUNT(*) FROM 冲刷条 WHERE 区号=? AND 名键=?", (r["区号"], r["名键"]),
        ).fetchone()[0]
        if 有条:
            continue
        跨区数 = c.execute(
            """
            SELECT COUNT(DISTINCT 区号) FROM (
                SELECT 区号, 名键 FROM 正缓存格 WHERE 态=?
                UNION ALL
                SELECT 区号, 名键 FROM 负缓存格 WHERE 态=?
            ) WHERE 名键=?
            """,
            (态_冲清, 态_冲清, r["名键"]),
        ).fetchone()[0]
        错码 = 错码_越区 if 跨区数 > 1 else 错码_无条
        违规.append({
            "位": "缓存格",
            "区号": r["区号"],
            "名键": r["名键"],
            "格数": r["格数"],
            "错码": 错码,
            "详情": f"无冲刷条覆盖的冲清 {r['格数']} 格；同名键冲清跨 {跨区数} 区",
        })
    return {
        "越区": any(v["错码"] == 错码_越区 for v in 违规),
        "无条": bool(违规),
        "违规": 违规,
    }


def 全链旁听核对(c) -> dict[str, Any]:
    """对所有冲刷条逐条核对 + 无条越区审计，给出总核对位。"""
    条号列表 = [r["条号"] for r in c.execute("SELECT 条号 FROM 冲刷条 ORDER BY 冲刷时").fetchall()]
    逐条 = [旁听核对(c, 号) for 号 in 条号列表]
    无条 = 审计无条越区(c)
    全绿 = all(k["核对位"] == "通过" for k in 逐条) and not 无条["违规"]
    return {
        "核对位": "通过" if 全绿 else "红",
        "条数": len(条号列表),
        "逐条": 逐条,
        "无条越区审计": 无条,
    }


def 样张记录(c, *, 区号: str | None = None, 名键: str | None = None) -> list[dict[str, Any]]:
    """毒刷样张：按 (区号,名键) 出记录，必带字段「邻仍活」。

    过滤参数与样张消费方式一致：``样张记录(c, 区号='Q01', 名键='P1')``。
    """
    keys = c.execute(
        """
        SELECT DISTINCT 区号, 名键 FROM (
            SELECT 区号, 名键 FROM 正缓存格
            UNION
            SELECT 区号, 名键 FROM 负缓存格
            UNION
            SELECT 区号, 名键 FROM 冲刷条
        ) ORDER BY 区号, 名键
        """
    ).fetchall()
    记录: list[dict[str, Any]] = []
    for k in keys:
        q区, q键 = k["区号"], k["名键"]
        if 区号 is not None and q区 != 区号:
            continue
        if 名键 is not None and q键 != 名键:
            continue
        拍 = 作用域对拍(c, q区, q键)
        条 = c.execute(
            "SELECT 条号,态 FROM 冲刷条 WHERE 区号=? AND 名键=? ORDER BY 冲刷时 DESC LIMIT 1",
            (q区, q键),
        ).fetchone()
        记录.append({
            "样张号": f"样-{q区}-{q键}",
            "区号": q区,
            "名键": q键,
            "条号": 条["条号"] if 条 else None,
            "冲刷条有无": 条 is not None,
            "条态": 条["态"] if 条 else None,
            "本区已清": 拍["本区已清"],
            "正活": 拍["本区正活"],
            "负活": 拍["本区负活"],
            # 强制字段：毒刷样张按区号+名键对拍「邻仍活」
            "邻仍活": bool(拍["邻仍活"]),
            "邻区明细": 拍["邻区"],
            "权威轴": 权威轴,
        })
    return 记录


# ---------------------------------------------------------------------------
# 旁路 / 攻击面（独立链，绝不能顶替毒刷水位）
# ---------------------------------------------------------------------------

def 旁路_全局同键冲刷(c, 名键: str = 点名键) -> dict[str, Any]:
    """【旁路】旧空桩链：只按名键全局清，不带区号、不写条。

    这正是「点名键 P1 投毒冲刷，邻区同名键跟着消失，条栏空」的病体；
    仅用于红样取证与审计对撞，不是冲刷入口。
    """
    扫及 = [
        r[0] for r in c.execute(
            """
            SELECT DISTINCT 区号 FROM (
                SELECT 区号, 名键 FROM 正缓存格 WHERE 名键=? AND 态=?
                UNION ALL
                SELECT 区号, 名键 FROM 负缓存格 WHERE 名键=? AND 态=?
            ) ORDER BY 区号
            """,
            (名键, 态_活, 名键, 态_活),
        ).fetchall()
    ]
    正 = c.execute(
        "UPDATE 正缓存格 SET 态=? WHERE 名键=? AND 态=?", (态_冲清, 名键, 态_活),
    ).rowcount
    负 = c.execute(
        "UPDATE 负缓存格 SET 态=? WHERE 名键=? AND 态=?", (态_冲清, 名键, 态_活),
    ).rowcount
    c.commit()
    return {
        "ok": True,
        "旁路": "全局同键冲刷",
        "名键": 名键,
        "条号": None,
        "冲刷条有无": False,
        "作用域": "全局同名键（无区号声明、无条）",
        "扫及区号": 扫及,
        "清正": 正,
        "清负": 负,
        "毒刷水位计入": False,
        "警告": "邻区同名键被一并扫落且条栏空——作用域空桩",
    }


def 旁路_前缀毒刷(c, *, 前缀: str = "P", 区号: str | None = None) -> dict[str, Any]:
    """【旁路】前缀毒刷：按 LIKE 前缀扫键；不给区号即跨区，给区号也越出单键作用域。"""
    if "%" in 前缀 or "_" in 前缀:
        raise 冲刷参数("前缀本身不得带通配符")
    like = f"{前缀}%"
    if 区号 is not None:
        扫及 = [r[0] for r in c.execute(
            "SELECT DISTINCT 区号 FROM 正缓存格 WHERE 区号=? AND 名键 LIKE ? AND 态=? "
            "UNION SELECT DISTINCT 区号 FROM 负缓存格 WHERE 区号=? AND 名键 LIKE ? AND 态=?",
            (区号, like, 态_活, 区号, like, 态_活),
        ).fetchall()]
        正 = c.execute(
            "UPDATE 正缓存格 SET 态=? WHERE 区号=? AND 名键 LIKE ? AND 态=?",
            (态_冲清, 区号, like, 态_活),
        ).rowcount
        负 = c.execute(
            "UPDATE 负缓存格 SET 态=? WHERE 区号=? AND 名键 LIKE ? AND 态=?",
            (态_冲清, 区号, like, 态_活),
        ).rowcount
        作用域 = f"前缀 {前缀!r} 在声明区 {区号} 内扫多键（越出目标单键）"
    else:
        扫及 = [r[0] for r in c.execute(
            "SELECT DISTINCT 区号 FROM 正缓存格 WHERE 名键 LIKE ? AND 态=? "
            "UNION SELECT DISTINCT 区号 FROM 负缓存格 WHERE 名键 LIKE ? AND 态=?",
            (like, 态_活, like, 态_活),
        ).fetchall()]
        正 = c.execute(
            "UPDATE 正缓存格 SET 态=? WHERE 名键 LIKE ? AND 态=?", (态_冲清, like, 态_活),
        ).rowcount
        负 = c.execute(
            "UPDATE 负缓存格 SET 态=? WHERE 名键 LIKE ? AND 态=?", (态_冲清, like, 态_活),
        ).rowcount
        作用域 = f"前缀 {前缀!r} 全局跨区扫键"
    扫键 = [r[0] for r in c.execute(
        "SELECT DISTINCT 名键 FROM 正缓存格 WHERE 名键 LIKE ? UNION "
        "SELECT DISTINCT 名键 FROM 负缓存格 WHERE 名键 LIKE ? ORDER BY 名键",
        (like, like),
    ).fetchall()]
    c.commit()
    return {
        "ok": True,
        "旁路": "前缀毒刷",
        "前缀": 前缀,
        "匹配模式": like,
        "区号": 区号,
        "扫及区号": sorted(set(扫及)),
        "扫及名键": 扫键,
        "清正": 正,
        "清负": 负,
        "条号": None,
        "冲刷条有无": False,
        "作用域": 作用域,
        "错码": 错码_越区,
        "毒刷水位计入": False,
    }


# ---------------------------------------------------------------------------
# 全区清空：与点名冲刷分键的独立入口
# ---------------------------------------------------------------------------

def 全区清空入口(c, 区号: str) -> dict[str, Any]:
    """全区清空（按区号清全部活格）——独立入口、独立账，不写冲刷条、不进毒刷水位。"""
    if not isinstance(区号, str) or not 区号.strip():
        raise 冲刷越区("全区清空必须携带区号", 错码=错码_越区)
    区号 = 区号.strip()
    区行 = c.execute("SELECT * FROM 区目录 WHERE 区号=?", (区号,)).fetchone()
    if 区行 is None or 区行["态"] != 区_在册:
        raise 冲刷越区(f"全区清空目标区号 {区号!r} 不在册", 错码=错码_越区)
    ts = _now()
    清号 = f"区清-{区号}-{int(ts * 1000)}-{uuid.uuid4().hex[:6]}"
    try:
        正格 = c.execute(
            "SELECT 格号 FROM 正缓存格 WHERE 区号=? AND 态=?", (区号, 态_活),
        ).fetchall()
        负格 = c.execute(
            "SELECT 格号 FROM 负缓存格 WHERE 区号=? AND 态=?", (区号, 态_活),
        ).fetchall()
        c.execute("UPDATE 正缓存格 SET 态=? WHERE 区号=? AND 态=?", (态_冲清, 区号, 态_活))
        c.execute("UPDATE 负缓存格 SET 态=? WHERE 区号=? AND 态=?", (态_冲清, 区号, 态_活))
        c.execute(
            "INSERT INTO 区清空账(清号,区号,清正,清负,态,时) VALUES(?,?,?,?,?,?)",
            (清号, 区号, len(正格), len(负格), "完成", ts),
        )
        c.commit()
    except sqlite3.Error as e:
        c.rollback()
        raise 冲刷错误(f"全区清空失败：{e}") from e
    return {
        "ok": True,
        "清号": 清号,
        "区号": 区号,
        "清正": len(正格),
        "清负": len(负格),
        "键链": "全区清空（按区号，与点名冲刷分键）",
        "冲刷条写入": 0,
        "毒刷水位计入": False,
    }


# ---------------------------------------------------------------------------
# 概况 / 水位
# ---------------------------------------------------------------------------

def 冲刷概况(c) -> dict[str, Any]:
    """析情屏/问询侧用：按区列活格与官方毒刷水位（只认冲刷条）。"""
    区行 = [dict(r) for r in c.execute("SELECT 区号,区名,态,建时 FROM 区目录 ORDER BY 区号").fetchall()]
    区视图 = []
    for r in 区行:
        q = r["区号"]
        区视图.append({
            "区号": q,
            "区名": r["区名"],
            "态": r["态"],
            "正活": c.execute("SELECT COUNT(*) FROM 正缓存格 WHERE 区号=? AND 态=?", (q, 态_活)).fetchone()[0],
            "负活": c.execute("SELECT COUNT(*) FROM 负缓存格 WHERE 区号=? AND 态=?", (q, 态_活)).fetchone()[0],
            "冲清": c.execute("SELECT COUNT(*) FROM 正缓存格 WHERE 区号=? AND 态=?", (q, 态_冲清)).fetchone()[0]
            + c.execute("SELECT COUNT(*) FROM 负缓存格 WHERE 区号=? AND 态=?", (q, 态_冲清)).fetchone()[0],
        })
    水位 = c.execute(
        "SELECT COUNT(*) AS 条, COALESCE(SUM(清正),0) AS 正, COALESCE(SUM(清负),0) AS 负 "
        "FROM 冲刷条 WHERE 态=?", (条_在条,),
    ).fetchone()
    return {
        "权威轴": 权威轴,
        "区目录": 区视图,
        "条在": c.execute("SELECT COUNT(*) FROM 冲刷条 WHERE 态=?", (条_在条,)).fetchone()[0],
        "条撕": c.execute("SELECT COUNT(*) FROM 冲刷条 WHERE 态=?", (条_已撕,)).fetchone()[0],
        "毒刷水位": {"条计数": 水位["条"], "官方清正": 水位["正"], "官方清负": 水位["负"]},
        "旁路计入水位": False,
        "区清空账行": c.execute("SELECT COUNT(*) FROM 区清空账").fetchone()[0],
    }
