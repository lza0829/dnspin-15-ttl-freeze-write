"""backend/tests 下运行时的夹具：poison_flush_ok / poison_flush_torn。

与仓库根 conftest.py 同口径；测试文件同时存在于仓库根与本目录，
保证「在 /workspace 跑根级命名文件」与「cd backend && pytest」两种点验方式都可用。
"""
from __future__ import annotations

import pathlib
import sqlite3
import sys

import pytest

BACKEND = pathlib.Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.modules import 析钉栈  # noqa: E402
from app.modules import 投毒冲刷 as 毒刷  # noqa: E402


class 毒刷台:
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


def _建台(tmp_path: pathlib.Path, 夹具名: str):
    库 = tmp_path / f"{夹具名}.db"
    c = sqlite3.connect(str(库))
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=8000")
    毒刷.初始化(c)
    析钉栈.清场归零(c)
    spec = 毒刷.播种毒刷场景(c, 夹具名)
    return c, spec


@pytest.fixture
def poison_flush_ok(tmp_path):
    c, spec = _建台(tmp_path, "poison_flush_ok")
    台 = 毒刷台(c, spec, tmp_path)
    yield 台
    c.close()


@pytest.fixture
def poison_flush_torn(tmp_path):
    c, spec = _建台(tmp_path, "poison_flush_torn")
    台 = 毒刷台(c, spec, tmp_path)
    异常 = None
    try:
        毒刷.冲刷入口(c, 台.本区, 台.名键, 故障点=spec.get("故障点", "条已写"))
    except 毒刷.冲刷半写 as e:
        异常 = e
    台.半写异常 = 异常
    yield 台
    c.close()
