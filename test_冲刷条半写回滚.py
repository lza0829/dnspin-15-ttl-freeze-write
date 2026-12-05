"""test_冲刷条半写回滚.py —— 点验链第 3 站：半写回滚。

冲刷与条一窗同进退：冲刷条/区声明/清格/账本在同一事务窗口，
任一注入半写故障（条已写后、正格清后）都必须整窗 ROLLBACK。
夹具 poison_flush_torn 在夹具期已制造「条已写」半写并被入口回滚；
本文件再补「清正后」中途故障与回滚后恢复冲绿。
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


def test_poison_flush_torn夹具_半写异常确实抛出(poison_flush_torn):
    f = poison_flush_torn
    assert isinstance(f.半写异常, 毒刷.冲刷半写)
    assert "半写" in str(f.半写异常)


def test_条已写后半写_整窗回滚不留残(poison_flush_torn):
    f = poison_flush_torn
    # 条与区声明同事务：回滚后一条都不许剩
    assert f.表行数("冲刷条") == 0
    assert f.表行数("区声明") == 0
    assert f.表行数("冲刷旁听账") == 0
    # 命中账不得出现半截冲刷账
    assert f.表行数("命中账", "命中态='冲刷清格'") == 0
    # 缓存两侧四区 P1 + 诱饵 P2 全部仍活（砍半后不许冒充清邻/清本）
    assert f.活数(f.本区, "正") == 1
    assert f.活数(f.本区, "负") == 1
    assert f.活数(f.邻区, "正") == 1
    assert f.活数(f.邻区, "负") == 1
    assert f.活数(f.本区, "正", 键="P2") == 1
    assert f.冲清数(f.本区, "正") == 0
    assert f.冲清数(f.邻区, "正") == 0


def test_回滚后连接干净_重新冲刷可绿(poison_flush_torn):
    f = poison_flush_torn
    # 回滚后的连接仍可开新窗：本清绿、邻活
    r = 毒刷.冲刷入口(f.c, f.本区, f.名键)
    assert r["ok"] is True and r["条号"]
    assert f.活数(f.本区, "正") == 0 and f.活数(f.本区, "负") == 0
    assert f.活数(f.邻区, "正") == 1 and f.活数(f.邻区, "负") == 1
    核 = 毒刷.旁听核对(f.c, r["条号"])
    assert 核["核对位"] == "通过", 核["违规"]


def test_清正后中途故障_正格更新也回滚(poison_flush_ok):
    f = poison_flush_ok
    with pytest.raises(毒刷.冲刷半写):
        毒刷.冲刷入口(f.c, f.本区, f.名键, 故障点="清正后")
    # 即使正格 UPDATE 已执行，回滚后本区正格仍活、条不存在
    assert f.表行数("冲刷条") == 0
    assert f.表行数("区声明") == 0
    assert f.活数(f.本区, "正") == 1
    assert f.活数(f.本区, "负") == 1
    assert f.活数(f.邻区, "正") == 1 and f.活数(f.邻区, "负") == 1
    assert f.表行数("命中账", "命中态='冲刷清格'") == 0
