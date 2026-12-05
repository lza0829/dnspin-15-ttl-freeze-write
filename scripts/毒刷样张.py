#!/usr/bin/env python3
"""scripts/毒刷样张.py —— 生成毒刷样张（按 区号 + 名键 过滤，必带字面字段「邻仍活」）。

流程（每次在全新临时库上跑，保证样张可复现）：
  1. 建库 → 投毒冲刷初始化 → 析钉栈清场（播种开态权威源）→ 装载 poison_flush_ok 场景；
  2. 对声明区 Q01 / 名键 P1 走**官方入口**点名冲刷（条与区声明同事务）；
  3. 出全部 (区号,名键) 样张 JSONL（每行一条，含「邻仍活」）；
  4. 按 --区号/--名键 过滤出目标样张（默认 Q01/P1），并附「本区已清/邻区仍活」
     对拍与冲刷条旁听核对位。

产物（毒刷工程袋/，与旁路袋严格分开放）：
  - 毒刷样张.jsonl                         全部样张
  - 毒刷样张_过滤_<区号>_<名键>.json        过滤后的目标样张记录
  - 毒刷样张_对拍_<区号>_<名键>.json        对拍 + 核对位 + 缓存两侧主写视图
用法：python3 scripts/毒刷样张.py [--区号 Q01] [--名键 P1]
"""
from __future__ import annotations

import argparse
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


def _缓存两侧视图(c) -> dict:
    """正负缓存格主写视图：每个种子格的区号/名键/态（核对缓存两侧主写清活）。"""
    out = {}
    for 侧, 表 in (("正", "正缓存格"), ("负", "负缓存格")):
        out[表] = [
            {"格号": r["格号"], "区号": r["区号"], "名键": r["名键"], "态": r["态"]}
            for r in c.execute(
                f"SELECT 格号,区号,名键,态 FROM {表} WHERE 名键 IN ('P1','P2') ORDER BY 区号,名键,格号"
            ).fetchall()
        ]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="生成投毒冲刷毒刷样张")
    ap.add_argument("--区号", default=毒刷.本区)
    ap.add_argument("--名键", default=毒刷.点名键)
    args = ap.parse_args()
    区号, 名键 = args.区号.strip(), args.名键.strip()

    BAG.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="poison-sample-") as td:
        库 = Path(td) / "样张.db"
        c = 毒刷.开连接(库)
        毒刷.初始化(c)
        析钉栈.清场归零(c)
        场景 = 毒刷.播种毒刷场景(c, "poison_flush_ok")

        回执 = 毒刷.冲刷入口(c, 区号, 名键)
        全部样张 = 毒刷.样张记录(c)
        过滤样张 = 毒刷.样张记录(c, 区号=区号, 名键=名键)
        对拍 = 毒刷.作用域对拍(c, 区号, 名键)
        核对 = 毒刷.旁听核对(c, 回执["条号"])
        概况 = 毒刷.冲刷概况(c)
        两侧 = _缓存两侧视图(c)
        c.close()

    戳 = time.strftime("%Y%m%d-%H%M%S")
    jsonl路径 = BAG / "毒刷样张.jsonl"
    with jsonl路径.open("w", encoding="utf-8") as f:
        for 记录 in 全部样张:
            f.write(json.dumps(记录, ensure_ascii=False) + "\n")

    过滤路径 = BAG / f"毒刷样张_过滤_{区号}_{名键}.json"
    过滤报告 = {
        "生成时间": time.strftime("%Y-%m-%d %H:%M:%S"),
        "过滤条件": {"区号": 区号, "名键": 名键},
        "夹具": "poison_flush_ok",
        "权威轴": 毒刷.权威轴,
        "场景seed": {"格": len(场景.get("格", [])), "问询": len(场景.get("问询", []))},
        "官方冲刷回执": {k: 回执[k] for k in ("ok", "条号", "声明号", "窗号", "区号", "名键",
                                          "清正", "清负", "账行", "条态", "邻仍活")},
        "样张记录": 过滤样张,
        "字段约定": "每条样张必含字面字段「邻仍活」，可与 /api/作用域对拍 对拍",
    }
    过滤路径.write_text(json.dumps(过滤报告, ensure_ascii=False, indent=2), encoding="utf-8")

    对拍路径 = BAG / f"毒刷样张_对拍_{区号}_{名键}.json"
    对拍报告 = {
        "生成时间": time.strftime("%Y-%m-%d %H:%M:%S"),
        "核对坐标": {"区号": 区号, "名键": 名键},
        "一对拍_本区已清邻区仍活": 对拍,
        "二冲刷条旁听核对位": 核对,
        "三缓存两侧主写视图": 两侧,
        "四区目录侧记账概况": 概况,
        "结论": "本区已清 / 邻区仍活；冲刷条含区号+名键+条号；缓存格无贴条轴",
    }
    对拍路径.write_text(json.dumps(对拍报告, ensure_ascii=False, indent=2), encoding="utf-8")

    金 = 过滤样张[0] if 过滤样张 else None
    通过 = (
        金 is not None
        and 金["本区已清"] is True
        and 金["邻仍活"] is True
        and 核对["核对位"] == "通过"
        and 核对["缓存格贴条轴"] is False
        and 概况["毒刷水位"] == {"条计数": 1, "官方清正": 1, "官方清负": 1}
    )
    print("=" * 72)
    print(f"毒刷样张生成（过滤 区号={区号} 名键={名键}）")
    print(f"  官方冲刷条: {回执['条号']} 清正={回执['清正']} 清负={回执['清负']}")
    print(f"  金样张: {json.dumps(金, ensure_ascii=False)}")
    print(f"  对拍: 本区已清={对拍['本区已清']} 邻仍活={对拍['邻仍活']} "
          f"邻区={[(x['区号'], x['正活'], x['负活']) for x in 对拍['邻区']]}")
    print(f"  核对位: {核对['核对位']}（贴条轴={核对['缓存格贴条轴']}）")
    print(f"  样张 JSONL : {jsonl路径}（{len(全部样张)} 行）")
    print(f"  过滤样张   : {过滤路径}")
    print(f"  对拍报告   : {对拍路径}")
    print("=" * 72)
    return 0 if 通过 else 1


if __name__ == "__main__":
    raise SystemExit(main())
