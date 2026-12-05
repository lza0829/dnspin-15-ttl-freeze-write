"""test_撕条后再冲红.py —— 点验链第 4 站：撕条再冲红。

冲刷条是区目录侧的一次性记账凭证。冲绿之后把条撕毁（置已撕 / 移除），
再拿原条号重冲必须判红（错码冲刷条已撕 / 错码冲刷条缺失），
核对位随之转红，且红窗不得产生任何新清理；另开新声明新条则可再冲绿
（证明红的是被撕断的凭证链，不是数据库被污染）。
"""
from __future__ import annotations

import pathlib
import sys

import pytest

_HERE = pathlib.Path(__file__).resolve()
for _cand in (_HERE.parent / "backend", _HERE.parents[1], _HERE.parents[1] / "backend"):
    if (_cand / "app" / "modules").is_dir():
        sys.path.insert(0, str(_cand))
        break

from app.modules import 投毒冲刷 as 毒刷  # noqa: E402


def test_撕条置已撕_原条重冲判红(poison_flush_ok):
    f = poison_flush_ok
    r = 毒刷.冲刷入口(f.c, f.本区, f.名键)
    条号 = r["条号"]
    assert 毒刷.撕条(f.c, 条号)["态"] == "已撕"
    assert f.条(条号)["态"] == "已撕"

    # 撕条后拿原条号再冲 → 红
    with pytest.raises(毒刷.冲刷拒绝) as ei:
        毒刷.冲刷入口(f.c, f.本区, f.名键, 条号=条号)
    assert ei.value.错码 == "错码冲刷条已撕"

    # 核对位对撕条链判红，并交齐坐标
    核 = 毒刷.旁听核对(f.c, 条号)
    assert 核["核对位"] == "红"
    assert any(v["错码"] == "错码冲刷条已撕" for v in 核["违规"])

    # 红窗没有新清理：邻区同名键仍活；本区状态维持首次冲刷结果
    assert f.活数(f.邻区, "正") == 1 and f.活数(f.邻区, "负") == 1
    assert f.活数(f.本区, "正") == 0 and f.活数(f.本区, "负") == 0
    # 没有多出第二条/第二份账
    assert f.表行数("冲刷条") == 1
    assert f.表行数("命中账", "命中态='冲刷清格'") == 2


def test_撕条移除_同号再冲判条缺失红(poison_flush_ok):
    f = poison_flush_ok
    r = 毒刷.冲刷入口(f.c, f.本区, f.名键)
    条号 = r["条号"]
    毒刷.撕条(f.c, 条号, 移除=True)
    assert f.条(条号) is None  # 条被撕走

    with pytest.raises(毒刷.冲刷拒绝) as ei:
        毒刷.冲刷入口(f.c, f.本区, f.名键, 条号=条号)
    assert ei.value.错码 == "错码冲刷条缺失"

    核 = 毒刷.旁听核对(f.c, 条号)
    assert 核["核对位"] == "红" and 核["冲刷条有无"] is False
    assert 核["错码"] == "错码冲刷条缺失"
    # 邻区仍活
    assert f.活数(f.邻区, "正") == 1 and f.活数(f.邻区, "负") == 1


def test_撕条后另开新声明新条_可再冲绿(poison_flush_ok):
    f = poison_flush_ok
    r1 = 毒刷.冲刷入口(f.c, f.本区, f.名键)
    毒刷.撕条(f.c, r1["条号"])

    # 不带旧条号、开新窗（新声明+新条）→ 绿；此时本区已无活格，计数为 0 但凭证成立
    r2 = 毒刷.冲刷入口(f.c, f.本区, f.名键)
    assert r2["ok"] is True and r2["条号"] != r1["条号"]
    assert r2["条态"] == "在条"
    核 = 毒刷.旁听核对(f.c, r2["条号"])
    assert 核["核对位"] == "通过", 核["违规"]
    # 旧撕条仍在账（墓碑），新条在条；邻区始终未被扫
    assert f.表行数("冲刷条") == 2
    assert f.活数(f.邻区, "正") == 1 and f.活数(f.邻区, "负") == 1


def test_无条可撕_撕条本身判红(poison_flush_ok):
    f = poison_flush_ok
    with pytest.raises(毒刷.冲刷拒绝) as ei:
        毒刷.撕条(f.c, "条-不存在-Q01-P1")
    assert ei.value.错码 == "错码冲刷条缺失"
