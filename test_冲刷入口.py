"""test_冲刷入口.py —— 冲刷入口单测（单独文件）。

覆盖 ``投毒冲刷.冲刷入口`` 的入口契约：
  - 参数/区声明校验与稳定错码；
  - 条与声明同窗、回执字段完整；
  - 点名冲刷与全区清空分键分账；
  - 真双线程多连接对撞（各清声明区 + 同条号胜败）；
  - HTTP 入口 /api/投毒冲刷（fastapi 可用时）。
"""
from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import threading

import pytest

_HERE = pathlib.Path(__file__).resolve()
for _cand in (_HERE.parent / "backend", _HERE.parents[1], _HERE.parents[1] / "backend"):
    if (_cand / "app" / "modules").is_dir():
        sys.path.insert(0, str(_cand))
        break

from app.modules import 投毒冲刷 as 毒刷  # noqa: E402


# ---------------------------------------------------------------------------
# 入口校验
# ---------------------------------------------------------------------------

def test_入口成功回执字段完整(poison_flush_ok):
    f = poison_flush_ok
    r = 毒刷.冲刷入口(f.c, f.本区, f.名键)
    必含 = {"ok", "权威轴", "条号", "声明号", "窗号", "区号", "名键",
            "清正", "清负", "账行", "条态", "邻区活", "邻仍活", "幂等"}
    assert 必含 <= set(r)
    assert r["ok"] is True and r["幂等"] is False
    assert r["权威轴"] == "区目录侧记账"
    assert r["条态"] == "在条" and r["邻仍活"] is True


@pytest.mark.parametrize("区号,名键,错码", [
    ("", "P1", "错码冲刷越区"),
    ("   ", "P1", "错码冲刷越区"),
    ("Q77", "P1", "错码冲刷越区"),
    ("Q01", "", "错码冲刷参数"),
    ("Q01", "P%", "错码冲刷越区"),
    ("Q01", "P_", "错码冲刷越区"),
])
def test_入口非法请求_稳定错码且无写(poison_flush_ok, 区号, 名键, 错码):
    f = poison_flush_ok
    with pytest.raises(毒刷.冲刷错误) as ei:
        毒刷.冲刷入口(f.c, 区号, 名键)
    assert ei.value.错码 == 错码
    assert f.表行数("冲刷条") == 0
    assert f.表行数("区声明") == 0


def test_条号改挂他区他键_冲突(poison_flush_ok):
    f = poison_flush_ok
    r = 毒刷.冲刷入口(f.c, f.本区, "P1")
    with pytest.raises(毒刷.冲刷冲突) as ei:
        毒刷.冲刷入口(f.c, f.邻区, "P1", 条号=r["条号"])
    assert ei.value.错码 == "错码冲刷条冲突"


# ---------------------------------------------------------------------------
# 分键：点名冲刷 vs 全区清空
# ---------------------------------------------------------------------------

def test_全区清空是独立入口_不写冲刷条(poison_flush_ok):
    f = poison_flush_ok
    r = 毒刷.全区清空入口(f.c, f.本区)
    assert r["ok"] is True
    # Q01 活格：P1 正/负 + P2 正 → 清正 2、清负 1
    assert r["清正"] == 2 and r["清负"] == 1
    assert r["冲刷条写入"] == 0 and r["毒刷水位计入"] is False
    # Q01 全部活格清空（P1 正负 + P2 正）
    assert f.活数(f.本区, "正") == 0  # P1 正 + P2 正 都清
    assert f.活数(f.本区, "负") == 0
    # 邻区 Q02/P1 不受全区清空影响
    assert f.活数(f.邻区, "正") == 1 and f.活数(f.邻区, "负") == 1
    # 独立账表有记录，冲刷条/区声明仍为空（两条键链拆开）
    assert f.表行数("区清空账") == 1
    assert f.表行数("冲刷条") == 0
    assert f.表行数("区声明") == 0
    概 = 毒刷.冲刷概况(f.c)
    assert 概["区清空账行"] == 1
    assert 概["毒刷水位"] == {"条计数": 0, "官方清正": 0, "官方清负": 0}


def test_全区清空未知区_越区红(poison_flush_ok):
    f = poison_flush_ok
    with pytest.raises(毒刷.冲刷越区) as ei:
        毒刷.全区清空入口(f.c, "Q99")
    assert ei.value.错码 == "错码冲刷越区"
    assert f.表行数("区清空账") == 0


# ---------------------------------------------------------------------------
# 真双线程（多连接、同库文件）
# ---------------------------------------------------------------------------

def test_真双线程各清声明区_只清本区(poison_flush_ok):
    f = poison_flush_ok
    库 = f.tmp_path / "poison_flush_ok.db"
    落点: dict[str, dict] = {}
    屏障 = threading.Barrier(2)

    def 工(名: str, 区: str):
        c = 毒刷.开连接(库)
        try:
            屏障.wait(timeout=10)
            r = 毒刷.冲刷入口(c, 区, "P1")
            落点[名] = {"ok": True, "r": r}
        except Exception as e:  # noqa: BLE001
            落点[名] = {"ok": False, "e": repr(e)}
        finally:
            c.close()

    t1 = threading.Thread(target=工, args=("本侧", f.本区))
    t2 = threading.Thread(target=工, args=("邻侧", f.邻区))
    t1.start(); t2.start(); t1.join(30); t2.join(30)
    assert 落点.get("本侧", {}).get("ok") is True, 落点
    assert 落点.get("邻侧", {}).get("ok") is True, 落点

    # 每个线程只清自己声明区：两区 P1 各自被本侧条清掉
    assert f.活数(f.本区, "正") == 0 and f.活数(f.本区, "负") == 0
    assert f.活数(f.邻区, "正") == 0 and f.活数(f.邻区, "负") == 0
    条 = f.c.execute("SELECT 区号,清正,清负 FROM 冲刷条 ORDER BY 区号").fetchall()
    assert [(r[0], r[1], r[2]) for r in 条] == [("Q01", 1, 1), ("Q02", 1, 1)]
    # 邻票抬不起本侧计数：每条命中账只挂自己区号
    assert f.表行数("命中账", "命中态='冲刷清格' AND 区号='Q01'") == 2
    assert f.表行数("命中账", "命中态='冲刷清格' AND 区号='Q02'") == 2
    越 = f.c.execute(
        "SELECT COUNT(*) FROM 命中账 h JOIN 冲刷条 t ON h.条号=t.条号 WHERE h.区号<>t.区号",
    ).fetchone()[0]
    assert 越 == 0
    全链 = 毒刷.全链旁听核对(f.c)
    assert 全链["核对位"] == "通过", 全链


def test_真双线程同条号对撞_仅胜方一窗_落败无残(poison_flush_ok):
    f = poison_flush_ok
    库 = f.tmp_path / "poison_flush_ok.db"
    同条 = "条-对撞-胜败-Q01-P1"
    进条门 = threading.Event()
    放行门 = threading.Event()
    落点: list[tuple] = []
    锁 = threading.Lock()
    屏障 = threading.Barrier(2)

    def 胜方():
        c = 毒刷.开连接(库)
        try:
            屏障.wait(timeout=10)

            def 钩子(阶段):
                if 阶段 == "条已写":
                    进条门.set()
                    放行门.wait(timeout=10)  # 持写事务停在条落库后、提交前

            r = 毒刷.冲刷入口(c, f.本区, "P1", 条号=同条, 窗中钩子=钩子)
            with 锁:
                落点.append(("胜方", "ok", r["条号"]))
        except Exception as e:  # noqa: BLE001
            with 锁:
                落点.append(("胜方", "err", type(e).__name__, getattr(e, "错码", None)))
        finally:
            c.close()

    def 败方():
        c = 毒刷.开连接(库)
        try:
            屏障.wait(timeout=10)
            # 等胜方条已落库（未提交）后发起同条号
            进条门.wait(timeout=10)
            r = 毒刷.冲刷入口(c, f.本区, "P1", 条号=同条)
            with 锁:
                落点.append(("败方", "ok", r.get("幂等")))
        except Exception as e:  # noqa: BLE001
            with 锁:
                落点.append(("败方", "err", type(e).__name__, getattr(e, "错码", None)))
        finally:
            c.close()

    t1 = threading.Thread(target=胜方)
    t2 = threading.Thread(target=败方)
    t1.start(); t2.start()
    assert 进条门.wait(timeout=10)
    # 给败方一点时间在同一文件上撞入写锁，再放行胜方提交
    threading.Event().wait(0.5)
    放行门.set()
    t1.join(30); t2.join(30)

    胜 = [x for x in 落点 if x[0] == "胜方"]
    败 = [x for x in 落点 if x[0] == "败方"]
    assert 胜 and 胜[0][1] == "ok", 落点
    # 败方要么被唯一约束判冲突回滚，要么在胜方提交后走幂等返回；
    # 无论哪种，库内同条只有一窗、计数不重复。
    assert f.表行数("冲刷条", "条号=?", 同条) == 1
    assert f.表行数("区声明", "条号=?", 同条) == 1
    assert f.表行数("命中账", "条号=?", 同条) == 2
    assert f.表行数("冲刷旁听账", "条号=?", 同条) == 5
    assert f.活数(f.本区, "正") == 0 and f.活数(f.本区, "负") == 0
    assert f.活数(f.邻区, "正") == 1 and f.活数(f.邻区, "负") == 1
    if 败 and 败[0][1] == "err":
        assert 败[0][3] == "错码冲刷条冲突"


# ---------------------------------------------------------------------------
# HTTP 入口（需要 fastapi/httpx；最小环境下自动跳过）
# ---------------------------------------------------------------------------

def test_http_冲刷入口与错码(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    monkeypatch.setenv("数据目录", str(tmp_path / "httpdata"))
    from fastapi.testclient import TestClient  # noqa: E402
    from app.main import app  # noqa: E402

    with TestClient(app) as client:
        assert client.get("/api/健康").status_code == 200
        r = client.post("/api/清场归零")
        assert r.status_code == 200
        r = client.post("/api/播种毒刷场景", json={})
        assert r.status_code == 200, r.text

        r = client.post("/api/投毒冲刷", json={"区号": "Q01", "名键": "P1"})
        assert r.status_code == 200, r.text
        j = r.json()
        assert j["ok"] is True and j["邻仍活"] is True and j["权威轴"] == "区目录侧记账"
        条号 = j["条号"]

        r = client.get(f"/api/冲刷核对/{条号}")
        assert r.status_code == 200 and r.json()["核对位"] == "通过"

        r = client.get("/api/作用域对拍", params={"区号": "Q01", "名键": "P1"})
        assert r.json()["本区已清"] is True and r.json()["邻仍活"] is True

        r = client.get("/api/冲刷样张", params={"区号": "Q01", "名键": "P1"})
        rows = r.json()
        assert len(rows) == 1 and rows[0]["邻仍活"] is True

        # 前缀毒刷经 HTTP 入口必须 400 且带稳定错码
        r = client.post("/api/投毒冲刷", json={"区号": "Q01", "名键": "P%"})
        assert r.status_code == 400
        assert r.json()["detail"]["错码"] == "错码冲刷越区"

        # 撕条 → 同条重冲 400（条已撕）
        r = client.post("/api/撕条", json={"条号": 条号})
        assert r.status_code == 200
        r = client.post("/api/投毒冲刷", json={"区号": "Q01", "名键": "P1", "条号": 条号})
        assert r.status_code == 400
        assert r.json()["detail"]["错码"] == "错码冲刷条已撕"

        # 全区清空分键入口
        r = client.post("/api/全区清空", json={"区号": "Q02"})
        assert r.status_code == 200 and r.json()["冲刷条写入"] == 0

        r = client.get("/api/冲刷概况")
        assert r.status_code == 200 and r.json()["权威轴"] == "区目录侧记账"
