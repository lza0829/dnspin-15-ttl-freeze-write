"""test_本区冲刷绿.py —— 点验链第 2 站：本清绿。

场景：seed 已在本区 Q01 与邻区 Q02 各塞同名键 P1 的正负活格。
走唯一官方入口 ``投毒冲刷.冲刷入口`` 对本区 Q01/P1 点名投毒冲刷后必须：
  - 本区 P1 正/负活格全清（冲清），诱饵 P2 不动；
  - 邻区 Q02 同名键 P1 正/负仍活（本清邻活）；
  - 冲刷条含 区号/名键/条号，且与区声明同窗落库；
  - 样张记录带「邻仍活」字段且可按 区号+名键 过滤对拍；
  - 旁听核对位=通过；命中账只记声明区，不把邻区记成本区成功。
"""
from __future__ import annotations

import pathlib
import sys

import pytest

# 双路径引导：本文件在仓库根或 backend/tests 下都能导入 app
_HERE = pathlib.Path(__file__).resolve()
for _cand in (_HERE.parent / "backend", _HERE.parents[1], _HERE.parents[1] / "backend"):
    if (_cand / "app" / "modules").is_dir():
        sys.path.insert(0, str(_cand))
        break

from app.modules import 投毒冲刷 as 毒刷  # noqa: E402


def test_本区P1冲刷_本区已清邻区仍活(poison_flush_ok):
    f = poison_flush_ok
    # 前置：两侧四区格都活
    assert f.活数(f.本区, "正") == 1
    assert f.活数(f.本区, "负") == 1
    assert f.活数(f.邻区, "正") == 1
    assert f.活数(f.邻区, "负") == 1

    r = 毒刷.冲刷入口(f.c, f.本区, f.名键)

    assert r["ok"] is True
    assert r["权威轴"] == "区目录侧记账"  # 权威轴唯一：区目录侧记账
    assert r["区号"] == "Q01" and r["名键"] == "P1"
    assert r["清正"] == 1 and r["清负"] == 1 and r["账行"] == 2
    assert r["邻仍活"] is True and r["邻区活"] == 2

    # 条三要素：条含区号、名键、条号（条号字符串本身也编码三者）
    条 = f.条(r["条号"])
    assert 条 is not None
    assert 条["条号"] and 条["区号"] == "Q01" and 条["名键"] == "P1"
    assert r["条号"].startswith("条-Q01-P1-")
    assert 条["态"] == "在条"
    # 条与区声明同事务挂接
    声明 = f.c.execute("SELECT * FROM 区声明 WHERE 条号=?", (r["条号"],)).fetchone()
    assert 声明 is not None
    assert 声明["区号"] == "Q01" and 声明["名键"] == "P1" and 声明["作用域"] == "声明区单键"

    # 本区正负两侧主写清活
    assert f.活数(f.本区, "正") == 0
    assert f.活数(f.本区, "负") == 0
    assert f.冲清数(f.本区, "正") == 1
    assert f.冲清数(f.本区, "负") == 1
    # 邻区同名键两侧仍活——投毒冲刷不得波及
    assert f.活数(f.邻区, "正") == 1
    assert f.活数(f.邻区, "负") == 1
    # 本区诱饵键 P2 不受点名 P1 影响
    assert f.活数(f.本区, "正", 键="P2") == 1

    # 正负缓存格页对拍
    拍 = 毒刷.作用域对拍(f.c, f.本区, f.名键)
    assert 拍["本区已清"] is True
    assert 拍["邻仍活"] is True
    邻 = next(x for x in 拍["邻区"] if x["区号"] == f.邻区)
    assert 邻["正活"] == 1 and 邻["负活"] == 1 and 邻["仍活"] is True

    # 样张按区号+名键过滤，字段「邻仍活」可对拍
    样 = 毒刷.样张记录(f.c, 区号="Q01", 名键="P1")
    assert len(样) == 1
    主样 = 样[0]
    assert 主样["区号"] == "Q01" and 主样["名键"] == "P1"
    assert 主样["冲刷条有无"] is True and 主样["条号"] == r["条号"]
    assert 主样["本区已清"] is True and 主样["邻仍活"] is True

    # 核对位通过，且核对报告交齐区号/名键/条有无/本清邻活
    核 = 毒刷.旁听核对(f.c, r["条号"])
    assert 核["核对位"] == "通过", 核["违规"]
    assert 核["冲刷条有无"] is True and 核["本区已清"] is True and 核["邻仍活"] is True
    assert 核["缓存格贴条轴"] is False  # 没有走缓存格侧贴条第二轴

    # 命中账只记声明区实际清格：邻区被扫不得记成本区成功
    账 = f.c.execute(
        "SELECT 区号, 名键, 命中态, COUNT(*) AS n FROM 命中账 WHERE 条号=? GROUP BY 区号,名键,命中态",
        (r["条号"],),
    ).fetchall()
    assert [dict(x) for x in 账] == [{"区号": "Q01", "名键": "P1", "命中态": "冲刷清格", "n": 2}]
    assert f.表行数("命中账", "条号=? AND 区号<>?", r["条号"], f.本区) == 0

    # 毒刷水位只认官方条计数，旁路/邻票抬不起来
    概 = 毒刷.冲刷概况(f.c)
    assert 概["权威轴"] == "区目录侧记账"
    assert 概["毒刷水位"] == {"条计数": 1, "官方清正": 1, "官方清负": 1}
    assert 概["旁路计入水位"] is False


def test_同条号重放幂等不重复清(poison_flush_ok):
    f = poison_flush_ok
    r1 = 毒刷.冲刷入口(f.c, f.本区, f.名键)
    r2 = 毒刷.冲刷入口(f.c, f.本区, f.名键, 条号=r1["条号"])
    assert r2["幂等"] is True and r2["条号"] == r1["条号"]
    assert f.表行数("冲刷条") == 1
    assert f.表行数("命中账", "命中态='冲刷清格'") == 2  # 重放不另记账
    assert f.活数(f.邻区, "正") == 1


@pytest.mark.parametrize("侧", ["正", "负"])
def test_绿样对邻区视角不翻案(poison_flush_ok, 侧):
    """邻区 Q02/P1 在本侧冲刷后仍是活格，邻区自己的对拍页显示仍活。"""
    f = poison_flush_ok
    毒刷.冲刷入口(f.c, f.本区, f.名键)
    assert f.活数(f.邻区, 侧) == 1
