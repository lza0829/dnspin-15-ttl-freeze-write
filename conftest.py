"""根级 pytest 夹具：poison_flush_ok / poison_flush_torn。

四个点验场景文件（test_本区冲刷绿 / test_邻区被扫红 /
test_冲刷条半写回滚 / test_撕条后再冲红）与 test_冲刷入口 共用本夹具。
夹具数据由 fixtures/poison_flush_ok.json、poison_flush_torn.json 驱动。
"""
from __future__ import annotations

import pathlib
import sqlite3
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.modules import 析钉栈  # noqa: E402
from app.modules import 投毒冲刷 as 毒刷  # noqa: E402


class 毒刷台:
    """夹具句柄：连接 + 场景坐标 + 常用核对查询。"""

    def __init__(self, c, spec, tmp_path):
        self.c = c
        self.spec = spec
        self.tmp_path = tmp_path
        self.本区 = spec["本区"]["区号"]
        self.邻区 = spec["邻区"]["区号"]
        self.名键 = spec["名键"]

    def 活数(self, 区号: str, 侧: str, 键: str | None = None) -> int:
        表 = "正缓存格" if 侧 == "正" else "负缓存格"
        return self.c.execute(
            f"SELECT COUNT(*) FROM {表} WHERE 区号=? AND 名键=? AND 态='活'",
            (区号, 键 or self.名键),
        ).fetchone()[0]

    def 冲清数(self, 区号: str, 侧: str, 键: str | None = None) -> int:
        表 = "正缓存格" if 侧 == "正" else "负缓存格"
        return self.c.execute(
            f"SELECT COUNT(*) FROM {表} WHERE 区号=? AND 名键=? AND 态='冲清'",
            (区号, 键 or self.名键),
        ).fetchone()[0]

    def 条(self, 条号: str) -> dict | None:
        r = self.c.execute("SELECT * FROM 冲刷条 WHERE 条号=?", (条号,)).fetchone()
        return dict(r) if r is not None else None

    def 表行数(self, 表: str, where: str = "", *args) -> int:
        sql = f"SELECT COUNT(*) FROM {表}" + (f" WHERE {where}" if where else "")
        return self.c.execute(sql, args).fetchone()[0]


def _建台(tmp_path: pathlib.Path, 夹具名: str) -> tuple[sqlite3.Connection, dict]:
    库 = tmp_path / f"{夹具名}.db"
    c = sqlite3.connect(str(库))
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=8000")
    # 投毒冲刷.初始化 会顺带建底座表并完成区号迁移
    毒刷.初始化(c)
    # 底座基线：权威源开态、权威答等（与主链 setup 同口径）
    析钉栈.清场归零(c)
    spec = 毒刷.播种毒刷场景(c, 夹具名)
    return c, spec


@pytest.fixture
def poison_flush_ok(tmp_path):
    """正夹具：本区 Q01/P1 与邻区 Q02/P1 正负活格齐备，P2 诱饵在本区。"""
    c, spec = _建台(tmp_path, "poison_flush_ok")
    台 = 毒刷台(c, spec, tmp_path)
    yield 台
    c.close()


@pytest.fixture
def poison_flush_torn(tmp_path):
    """半写夹具：按 poison_flush_torn.json 的故障点制造半写，入口已整窗回滚。"""
    c, spec = _建台(tmp_path, "poison_flush_torn")
    台 = 毒刷台(c, spec, tmp_path)
    异常: Exception | None = None
    try:
        毒刷.冲刷入口(
            c,
            台.本区,
            台.名键,
            故障点=spec.get("故障点", "条已写"),
        )
    except 毒刷.冲刷半写 as e:
        异常 = e
    台.半写异常 = 异常
    yield 台
    c.close()
