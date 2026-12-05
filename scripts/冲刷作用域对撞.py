#!/usr/bin/env python3
"""scripts/冲刷作用域对撞.py —— 投毒冲刷作用域双线程对撞（真实线程、多连接、同库文件）。

两幕：
  A. 双线程各持一个连接、Barrier 同步，分别对自己的**声明区** Q01 / Q02 点名冲刷 P1。
     断言：每个线程只清自己声明区的键；冲刷条计数、命中账区号严格挂本侧；
     全链旁听核对通过——「双线程只清声明区」。
  B. 双线程拿**同一条号**对撞同一声明区 Q01/P1：胜方在条落库后、提交前被钩子
     停住，败方撞入同一写窗；放行后胜方提交，败方唯一约束冲突整窗回滚。
     断言：同条只留胜方一窗（条/声明/账/旁听各一份），败方零残留，
     邻区 Q02/P1 始终活——「真双线程只留声明区胜方；落败侧不留残绿」。

结果写入 毒刷工程袋/冲刷作用域对撞结果.json；全部断言通过退出码 0，否则 1。
用法：python3 scripts/冲刷作用域对撞.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from app.modules import 投毒冲刷 as 毒刷  # noqa: E402
from app.modules import 析钉栈  # noqa: E402

BAG = REPO / "毒刷工程袋"


def _核验_scope(库: Path) -> dict:
    c = 毒刷.开连接(库)
    try:
        条 = [dict(r) for r in c.execute("SELECT 条号,区号,名键,清正,清负,态 FROM 冲刷条 ORDER BY 区号,条号")]
        跨区账 = c.execute(
            "SELECT COUNT(*) FROM 命中账 h JOIN 冲刷条 t ON h.条号=t.条号 WHERE h.区号<>t.区号",
        ).fetchone()[0]
        越审 = 毒刷.审计无条越区(c)
        全链 = 毒刷.全链旁听核对(c)
        return {
            "冲刷条": 条,
            "跨区命中账行": 跨区账,
            "Q01_P1_正活": c.execute(
                "SELECT COUNT(*) FROM 正缓存格 WHERE 区号='Q01' AND 名键='P1' AND 态='活'").fetchone()[0],
            "Q01_P1_负活": c.execute(
                "SELECT COUNT(*) FROM 负缓存格 WHERE 区号='Q01' AND 名键='P1' AND 态='活'").fetchone()[0],
            "Q02_P1_正活": c.execute(
                "SELECT COUNT(*) FROM 正缓存格 WHERE 区号='Q02' AND 名键='P1' AND 态='活'").fetchone()[0],
            "Q02_P1_负活": c.execute(
                "SELECT COUNT(*) FROM 负缓存格 WHERE 区号='Q02' AND 名键='P1' AND 态='活'").fetchone()[0],
            "无条越区审计": 越审,
            "全链核对位": 全链["核对位"],
        }
    finally:
        c.close()


def 阶段A(工作目录: Path) -> tuple[dict, bool]:
    库 = 工作目录 / "对撞_各清声明区.db"
    c0 = 毒刷.开连接(库)
    c0.execute("PRAGMA journal_mode=WAL")
    毒刷.初始化(c0)
    析钉栈.清场归零(c0)  # 播种开态权威源，与 pytest 夹具建台顺序一致
    毒刷.播种毒刷场景(c0, "poison_flush_ok")
    c0.close()

    落点: dict[str, dict] = {}
    屏障 = threading.Barrier(2)

    def 工(名: str, 区: str):
        c = 毒刷.开连接(库)
        try:
            屏障.wait(timeout=15)
            r = 毒刷.冲刷入口(c, 区, "P1")
            落点[名] = {"态": "成", "条号": r["条号"], "区号": r["区号"], "名键": r["名键"],
                        "清正": r["清正"], "清负": r["清负"], "账行": r["账行"],
                        "回执邻仍活": r["邻仍活"]}
        except Exception as e:  # noqa: BLE001
            落点[名] = {"态": "败", "异常": repr(e), "错码": getattr(e, "错码", None)}
        finally:
            c.close()

    t1 = threading.Thread(target=工, args=("本侧Q01", 毒刷.本区), name="对撞-本侧")
    t2 = threading.Thread(target=工, args=("邻侧Q02", 毒刷.邻区), name="对撞-邻侧")
    t1.start(); t2.start(); t1.join(30); t2.join(30)

    核 = _核验_scope(库)
    通过 = (
        落点.get("本侧Q01", {}).get("态") == "成"
        and 落点.get("邻侧Q02", {}).get("态") == "成"
        and {(t["区号"], t["清正"], t["清负"]) for t in 核["冲刷条"]} == {("Q01", 1, 1), ("Q02", 1, 1)}
        and 核["跨区命中账行"] == 0
        and 核["Q01_P1_正活"] == 0 and 核["Q01_P1_负活"] == 0
        and 核["Q02_P1_正活"] == 0 and 核["Q02_P1_负活"] == 0
        and not 核["无条越区审计"]["违规"]
        and 核["全链核对位"] == "通过"
    )
    return {"线程落点": 落点, "核验": 核, "通过": 通过}, 通过


def 阶段B(工作目录: Path) -> tuple[dict, bool]:
    库 = 工作目录 / "对撞_同条胜败.db"
    c0 = 毒刷.开连接(库)
    c0.execute("PRAGMA journal_mode=WAL")
    毒刷.初始化(c0)
    析钉栈.清场归零(c0)
    毒刷.播种毒刷场景(c0, "poison_flush_ok")
    c0.close()

    同条 = "条-对撞胜败-Q01-P1"
    进条门 = threading.Event()
    放行门 = threading.Event()
    落点: list[dict] = []
    锁 = threading.Lock()
    屏障 = threading.Barrier(2)

    def 胜方():
        c = 毒刷.开连接(库)
        try:
            屏障.wait(timeout=15)

            def 钩子(阶段: str):
                if 阶段 == "条已写":
                    进条门.set()
                    放行门.wait(timeout=15)  # 持写事务停在条落库后、提交前

            r = 毒刷.冲刷入口(c, 毒刷.本区, "P1", 条号=同条, 窗中钩子=钩子)
            with 锁:
                落点.append({"角色": "胜方", "态": "成", "条号": r["条号"]})
        except Exception as e:  # noqa: BLE001
            with 锁:
                落点.append({"角色": "胜方", "态": "败", "异常": repr(e), "错码": getattr(e, "错码", None)})
        finally:
            c.close()

    def 败方():
        c = 毒刷.开连接(库)
        try:
            屏障.wait(timeout=15)
            进条门.wait(timeout=15)
            time.sleep(0.3)  # 给败方连接足够时间撞入写锁/唯一约束
            r = 毒刷.冲刷入口(c, 毒刷.本区, "P1", 条号=同条)
            with 锁:
                落点.append({"角色": "败方", "态": "成(幂等)", "幂等": r.get("幂等")})
        except Exception as e:  # noqa: BLE001
            with 锁:
                落点.append({"角色": "败方", "态": "败", "异常": repr(e), "错码": getattr(e, "错码", None)})
        finally:
            c.close()

    t1 = threading.Thread(target=胜方, name="对撞-胜方")
    t2 = threading.Thread(target=败方, name="对撞-败方")
    t1.start(); t2.start()
    assert 进条门.wait(timeout=15), "胜方钩子未触发"
    time.sleep(0.6)  # 等败方在同一文件上发起同条写
    放行门.set()
    t1.join(30); t2.join(30)

    c = 毒刷.开连接(库)
    try:
        核验 = {
            "同条冲刷条": c.execute("SELECT COUNT(*) FROM 冲刷条 WHERE 条号=?", (同条,)).fetchone()[0],
            "同条区声明": c.execute("SELECT COUNT(*) FROM 区声明 WHERE 条号=?", (同条,)).fetchone()[0],
            "同条命中账": c.execute("SELECT COUNT(*) FROM 命中账 WHERE 条号=?", (同条,)).fetchone()[0],
            "同条旁听账": c.execute("SELECT COUNT(*) FROM 冲刷旁听账 WHERE 条号=?", (同条,)).fetchone()[0],
            "Q01_P1_活": (
                c.execute("SELECT COUNT(*) FROM 正缓存格 WHERE 区号='Q01' AND 名键='P1' AND 态='活'").fetchone()[0]
                + c.execute("SELECT COUNT(*) FROM 负缓存格 WHERE 区号='Q01' AND 名键='P1' AND 态='活'").fetchone()[0]
            ),
            "Q02_P1_活": (
                c.execute("SELECT COUNT(*) FROM 正缓存格 WHERE 区号='Q02' AND 名键='P1' AND 态='活'").fetchone()[0]
                + c.execute("SELECT COUNT(*) FROM 负缓存格 WHERE 区号='Q02' AND 名键='P1' AND 态='活'").fetchone()[0]
            ),
            "总冲刷条": c.execute("SELECT COUNT(*) FROM 冲刷条").fetchone()[0],
        }
    finally:
        c.close()

    胜 = next((x for x in 落点 if x["角色"] == "胜方"), {})
    败 = next((x for x in 落点 if x["角色"] == "败方"), {})
    通过 = (
        胜.get("态") == "成"
        and 核验["同条冲刷条"] == 1
        and 核验["同条区声明"] == 1
        and 核验["同条命中账"] == 2
        and 核验["同条旁听账"] == 5
        and 核验["Q01_P1_活"] == 0
        and 核验["Q02_P1_活"] == 2
        and 核验["总冲刷条"] == 1
        and (败.get("态") == "败" and 败.get("错码") == 毒刷.错码_条冲突
             or 败.get("态", "").startswith("成"))
    )
    return {"线程落点": 落点, "核验": 核验, "通过": 通过,
            "对撞形态": "败方约束冲突整窗回滚" if 败.get("态") == "败" else "败方提交后幂等返回"}, 通过


def main() -> int:
    BAG.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="poison-flush-collision-") as td:
        工作 = Path(td)
        甲, 甲过 = 阶段A(工作)
        乙, 乙过 = 阶段B(工作)

    总过 = 甲过 and 乙过
    报告 = {
        "脚本": "scripts/冲刷作用域对撞.py",
        "任务": "投毒冲刷作用域：双线程只清声明区；同条对撞只留声明区胜方",
        "权威轴": 毒刷.权威轴,
        "运行时间": time.strftime("%Y-%m-%d %H:%M:%S"),
        "Python": sys.version.split()[0],
        "阶段A_双线程各清声明区": 甲,
        "阶段B_同条号胜败对撞": 乙,
        "结论": "双线程只清声明区；同条对撞仅留声明区胜方，落败侧整窗回滚不留残绿"
        if 总过 else "对撞核验存在红项，见各阶段",
        "总通过": 总过,
    }
    out = BAG / "冲刷作用域对撞结果.json"
    out.write_text(json.dumps(报告, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 72)
    print("冲刷作用域对撞（真双线程）")
    print(f"  阶段A 双线程各清声明区 : {'绿' if 甲过 else '红'}")
    for 名, x in 甲["线程落点"].items():
        print(f"    - {名}: {x}")
    print(f"    核验: 跨区账={甲['核验']['跨区命中账行']} 全链={甲['核验']['全链核对位']}")
    print(f"  阶段B 同条号胜败对撞   : {'绿' if 乙过 else '红'}（{乙['对撞形态']}）")
    for x in 乙["线程落点"]:
        print(f"    - {x}")
    print(f"    核验: {乙['核验']}")
    print(f"  结果已写: {out}")
    print("=" * 72)
    return 0 if 总过 else 1


if __name__ == "__main__":
    raise SystemExit(main())
