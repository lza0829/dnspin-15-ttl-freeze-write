"""test_邻区被扫红.py —— 点验链第 1 站：邻扫红。

点名键 P1 的投毒冲刷若走「无区作用域空桩 / 全局同名键 / 前缀毒刷」旁路，
邻区 Q02 同名键会跟着消失且条栏空。本文件钉死红线：
  1. 官方冲刷入口对「无区号 / 不在册区号 / 通配前缀名键」一律拒绝，
     错码必须是 ``错码冲刷越区``，且库内一格不动；
  2. 旁路全局同键冲刷/前缀毒刷即便真的扫到邻区（红样取证），
     全链审计必须判红：无条却扫邻区同名键 → 错码冲刷越区；
  3. 任何情况下邻区活格都不得被官方入口扫掉。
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


def test_无区号点名_入口判越区红(poison_flush_ok):
    f = poison_flush_ok
    with pytest.raises(毒刷.冲刷越区) as ei:
        毒刷.冲刷入口(f.c, "", "P1")
    assert ei.value.错码 == "错码冲刷越区"
    # 拒绝发生在窗前，库内无任何冲刷痕迹
    assert f.表行数("冲刷条") == 0
    assert f.表行数("区声明") == 0
    assert f.活数(f.邻区, "正") == 1 and f.活数(f.邻区, "负") == 1
    assert f.活数(f.本区, "正") == 1 and f.活数(f.本区, "负") == 1


def test_区号不在区目录_判越区红(poison_flush_ok):
    f = poison_flush_ok
    with pytest.raises(毒刷.冲刷越区) as ei:
        毒刷.冲刷入口(f.c, "Q99", "P1")
    assert ei.value.错码 == "错码冲刷越区"
    assert f.表行数("冲刷条") == 0
    assert f.活数(f.邻区, "正") == 1


@pytest.mark.parametrize("坏键", ["P%", "P_", "P*", "P?"])
def test_前缀通配毒刷_官方入口拒为越区(poison_flush_ok, 坏键):
    f = poison_flush_ok
    with pytest.raises(毒刷.冲刷越区) as ei:
        毒刷.冲刷入口(f.c, f.本区, 坏键)
    assert ei.value.错码 == "错码冲刷越区"
    # 拒绝后两区 P1 与诱饵 P2 全部原样存活
    assert f.活数(f.本区, "正") == 1 and f.活数(f.本区, "负") == 1
    assert f.活数(f.邻区, "正") == 1 and f.活数(f.邻区, "负") == 1
    assert f.活数(f.本区, "正", 键="P2") == 1
    assert f.表行数("冲刷条") == 0


def test_全局同键旁路扫落邻区_审计判红(poison_flush_ok):
    """红样：旧空桩链只按名键 P1 全局清 → 邻区同名键跟着消失、条栏空。

    这是被否决的病体链；审计必须把它识别为「无条扫邻区」并给错码冲刷越区。
    """
    f = poison_flush_ok
    旁 = 毒刷.旁路_全局同键冲刷(f.c, "P1")

    # 毒发取证：旁路确实扫及两区、无条
    assert 旁["条号"] is None and 旁["冲刷条有无"] is False
    assert set(旁["扫及区号"]) == {"Q01", "Q02"}
    assert 旁["清正"] == 2 and 旁["清负"] == 2  # 两区各一正一负
    assert f.活数(f.邻区, "正") == 0 and f.活数(f.邻区, "负") == 0
    assert f.表行数("冲刷条") == 0  # 条栏空

    审 = 毒刷.审计无条越区(f.c)
    assert 审["越区"] is True
    越违规 = [v for v in 审["违规"] if v["错码"] == "错码冲刷越区"]
    assert len(越违规) >= 1
    assert {v["区号"] for v in 越违规} == {"Q01", "Q02"}
    assert all(v["名键"] == "P1" for v in 越违规)

    全链 = 毒刷.全链旁听核对(f.c)
    assert 全链["核对位"] == "红"
    assert 全链["无条越区审计"]["越区"] is True


def test_前缀毒刷旁路_同样判红且不顶水位(poison_flush_ok):
    f = poison_flush_ok
    旁 = 毒刷.旁路_前缀毒刷(f.c, 前缀="P")
    assert 旁["错码"] == "错码冲刷越区"
    assert set(旁["扫及区号"]) == {"Q01", "Q02"}
    assert set(旁["扫及名键"]) == {"P1", "P2"}  # 前缀 P 连诱饵一起扫
    # 旁路产物明确不计入毒刷水位
    assert 旁["毒刷水位计入"] is False
    概 = 毒刷.冲刷概况(f.c)
    assert 概["毒刷水位"] == {"条计数": 0, "官方清正": 0, "官方清负": 0}
    assert 概["条在"] == 0
    审 = 毒刷.审计无条越区(f.c)
    assert 审["越区"] is True


def test_官方本清绿_邻区在审计中不被判扫(poison_flush_ok):
    """对照：官方入口只清 Q01/P1 后，审计无越区违规，邻区仍活。"""
    f = poison_flush_ok
    r = 毒刷.冲刷入口(f.c, f.本区, "P1")
    审 = 毒刷.审计无条越区(f.c)
    # Q01/P1 的冲清有条覆盖；Q02/P1 仍活、无冲清痕迹
    assert 审["违规"] == []
    核 = 毒刷.旁听核对(f.c, r["条号"])
    assert 核["核对位"] == "通过" and 核["邻仍活"] is True
