#!/usr/bin/env python3
"""scripts/冲刷条半写.py —— 冲刷条半写故障注入与整窗回滚演示。

按验收链「邻扫红 → 本清绿 → 半写回滚 → 撕条再冲红」中的**半写回滚**一环：
  第一幕：装载夹具 poison_flush_torn（与 poison_flush_ok 同 seed，故障点=条已写），
          冲刷窗口在「区声明 + 冲刷条落库后、清格前」注入 冲刷半写；
          入口必须在同一事务内回滚——残条/残声明/残旁听/残账全部为 0，
          五个种子格全部仍活，邻区 Q02/P1 依旧活（砍半后绝不冒充清邻）。
  第二幕：故障点=清正后（正格 UPDATE 已执行、账未写时砍窗），验证已执行的
          清格 UPDATE 也随事务回滚，本区 P1 正格重新为活。
  恢复：第一幕同库再走一次无故障冲刷，必须本清邻活、旁听核对通过。

结果写入 毒刷工程袋/冲刷条半写结果.json；全部断言通过退出码 0，否则 1。
用法：python3 scripts/冲刷条半写.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from app.modules import 投毒冲刷 as 毒刷  # noqa: E402
from app.modules import 析钉栈  # noqa: E402

BAG = REPO / "毒刷工程袋"

五通知 = [
    ("Q01", "正", "P1"), ("Q01", "负", "P1"),
    ("Q02", "正", "P1"), ("Q02", "负", "P1"),
    ("Q01", "正", "P2"),
]


def _活数(c, 区号: str, 侧: str, 名键: str) -> int:
    表 = "正缓存格" if 侧 == "正" else "负缓存格"
    return c.execute(
        f"SELECT COUNT(*) FROM {表} WHERE 区号=? AND 名键=? AND 态='活'",
        (区号, 名键),
    ).fetchone()[0]


def _格快照(c) -> dict:
    return {f"{区}-{侧}-{键}": _活数(c, 区, 侧, 键) for 区, 侧, 键 in 五通知}


def _账计数(c) -> dict:
    return {
        "冲刷条": c.execute("SELECT COUNT(*) FROM 冲刷条").fetchone()[0],
        "区声明": c.execute("SELECT COUNT(*) FROM 区声明").fetchone()[0],
        "冲刷旁听账": c.execute("SELECT COUNT(*) FROM 冲刷旁听账").fetchone()[0],
        "命中账_冲刷清格": c.execute(
            "SELECT COUNT(*) FROM 命中账 WHERE 命中态='冲刷清格'").fetchone()[0],
        "区清空账": c.execute("SELECT COUNT(*) FROM 区清空账").fetchone()[0],
    }


def _演一幕(工作目录: Path, 幕名: str, 故障点: str, 夹具: str) -> dict:
    库 = 工作目录 / f"半写_{故障点}.db"
    c = 毒刷.开连接(库)
    毒刷.初始化(c)
    析钉栈.清场归零(c)  # 播种开态权威源，与 pytest 夹具建台顺序一致
    毒刷.播种毒刷场景(c, 夹具)

    故障捕获: dict = {"触发": False}
    try:
        毒刷.冲刷入口(c, 毒刷.本区, 毒刷.点名键, 故障点=故障点)
    except 毒刷.冲刷半写 as e:
        故障捕获 = {"触发": True, "异常类型": type(e).__name__,
                  "错码": e.错码, "详情": e.详情}
    except Exception as e:  # noqa: BLE001
        故障捕获 = {"触发": False, "异常类型": type(e).__name__, "repr": repr(e)}

    账 = _账计数(c)
    格 = _格快照(c)
    对拍 = 毒刷.作用域对拍(c, 毒刷.本区, 毒刷.点名键)
    审计 = 毒刷.审计无条越区(c)

    回滚干净 = (
        故障捕获.get("触发") is True
        and all(v == 0 for k, v in 账.items() if k != "区清空账")
        and all(v == 1 for v in 格.values())
        and 对拍["本区正活"] == 1 and 对拍["本区负活"] == 1
        and 对拍["邻区"][0]["正活"] == 1 and 对拍["邻区"][0]["负活"] == 1
        and 对拍["邻仍活"] is True
        and not 审计["违规"]
    )
    幕 = {
        "幕": 幕名,
        "注入故障点": 故障点,
        "夹具": 夹具,
        "故障捕获": 故障捕获,
        "回滚后账计数": 账,
        "回滚后格活数": 格,
        "作用域对拍_回滚后": {
            "本区正活": 对拍["本区正活"], "本区负活": 对拍["本区负活"],
            "本区已清": 对拍["本区已清"], "邻仍活": 对拍["邻仍活"],
            "邻区明细": 对拍["邻区"],
        },
        "无条越区审计": 审计,
        "回滚干净": 回滚干净,
    }

    # 第一幕同库恢复：无故障冲刷必须绿
    恢复 = None
    if 幕名 == "第一幕_条已写":
        r = 毒刷.冲刷入口(c, 毒刷.本区, 毒刷.点名键)
        核 = 毒刷.旁听核对(c, r["条号"])
        恢复 = {
            "回执": {k: r[k] for k in ("ok", "条号", "权威轴", "清正", "清负", "账行", "邻仍活", "条态")},
            "核对位": 核["核对位"],
            "缓存格贴条轴": 核["缓存格贴条轴"],
            "恢复后格活数": _格快照(c),
            "恢复后账计数": _账计数(c),
        }
        幕["恢复冲刷"] = 恢复
        幕["恢复绿"] = (
            r["ok"] is True and r["邻仍活"] is True
            and r["清正"] == 1 and r["清负"] == 1
            and 核["核对位"] == "通过" and 核["缓存格贴条轴"] is False
            and 恢复["恢复后格活数"][f"Q01-正-P1"] == 0
            and 恢复["恢复后格活数"][f"Q01-负-P1"] == 0
            and 恢复["恢复后格活数"][f"Q02-正-P1"] == 1
            and 恢复["恢复后格活数"][f"Q02-负-P1"] == 1
        )

    c.close()
    return 幕


def main() -> int:
    BAG.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="poison-flush-torn-") as td:
        工作 = Path(td)
        一幕 = _演一幕(工作, "第一幕_条已写", "条已写", "poison_flush_torn")
        二幕 = _演一幕(工作, "第二幕_清正后", "清正后", "poison_flush_ok")

    总过 = bool(一幕["回滚干净"] and 一幕.get("恢复绿") and 二幕["回滚干净"])
    报告 = {
        "脚本": "scripts/冲刷条半写.py",
        "任务": "冲刷条与区声明同事务一窗同进退；半写整窗回滚；砍半后不许冒充清邻",
        "权威轴": 毒刷.权威轴,
        "运行时间": time.strftime("%Y-%m-%d %H:%M:%S"),
        "Python": sys.version.split()[0],
        "第一幕_条已写_夹具torn": 一幕,
        "第二幕_清正后": 二幕,
        "铁律核对": [
            "残条/残声明/残旁听/残账均为 0（同事务回滚）",
            "五个种子格全部仍活，含已执行 UPDATE 后砍窗的清正后幕",
            "邻区 Q02/P1 始终活：半写不得被记成本区清邻成功",
            "回滚后同库恢复冲刷本清邻活、核对位通过、缓存格无贴条轴",
        ],
        "总通过": 总过,
    }
    out = BAG / "冲刷条半写结果.json"
    out.write_text(json.dumps(报告, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 72)
    print("冲刷条半写演示（故障注入 + 事务回滚）")
    for 幕 in (一幕, 二幕):
        print(f"  {幕['幕']}（故障点={幕['注入故障点']}）: {'绿·回滚干净' if 幕['回滚干净'] else '红'}")
        print(f"    故障捕获: {幕['故障捕获']}")
        print(f"    回滚后账: {幕['回滚后账计数']}")
        print(f"    回滚后格活: {幕['回滚后格活数']}")
        print(f"    邻仍活: {幕['作用域对拍_回滚后']['邻仍活']}")
    if 一幕.get("恢复冲刷"):
        r = 一幕["恢复冲刷"]
        print(f"  恢复冲刷: 条号={r['回执']['条号']} 核对={r['核对位']} "
              f"清正={r['回执']['清正']} 清负={r['回执']['清负']} 邻仍活={r['回执']['邻仍活']} "
              f"-> {'绿' if 一幕['恢复绿'] else '红'}")
    print(f"  结果已写: {out}")
    print("=" * 72)
    return 0 if 总过 else 1


if __name__ == "__main__":
    raise SystemExit(main())
