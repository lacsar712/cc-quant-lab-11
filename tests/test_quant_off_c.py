# -*- coding: utf-8 -*-
"""争用失败测：停用与开批并发，脏批不得落成。"""
import asyncio
import sqlite3

import pytest

pytestmark = pytest.mark.asyncio


async def _login(c):
    resp = await c.post("/api/login", json={"username": "admin", "password": "123456"})
    assert resp.status_code == 200


async def test_concurrent_disable_and_open_never_lands_dirty(client, off_incident):
    from app.main import app as quart_app

    db_path = off_incident["db_path"]
    async with quart_app.test_client() as c1, quart_app.test_client() as c2:
        await _login(c1)
        await _login(c2)
        for i in range(5):
            reg = await c1.post(
                "/api/strategies",
                json={
                    "name": f"争用策#{i}",
                    "note": "并发事故夹具：停用与开批同时顶",
                    "params": {"fast": 5, "slow": 20},
                    "status": "就绪",
                },
            )
            assert reg.status_code == 201
            rid = (await reg.get_json())["id"]
            await asyncio.gather(
                c1.put(f"/api/strategies/{rid}", json={"status": "停用"}),
                c2.post(
                    "/api/backtest/run",
                    json={"strategy_id": rid, "symbol_id": 1, "capital": 500000},
                ),
            )
            strat_list = await c1.get("/api/strategies")
            rows = (await strat_list.get_json()).get("items") or []
            mine_strat = [s for s in rows if s["id"] == rid]
            assert len(mine_strat) == 1
            assert mine_strat[0]["状态"] == "停用"

            items = (await (await c1.get("/api/backtest/batches")).get_json()).get("items") or []
            mine = [b for b in items if b["策略_id"] == rid]
            for b in mine:
                assert b["开批状态"] in ("就绪", "启用")
                assert b["脏批"] is False
                assert b["计入统计"] is False

        overview = await c1.get("/api/overview")
        counts = (await overview.get_json()).get("counts") or {}
        assert counts.get("回测批次") == 0
        assert counts.get("回测脏批") == 0

        # 跨表联查：现行表计数须与启用段联查结果同票，且不得有无指纹批
        conn = sqlite3.connect(db_path)
        counted = conn.execute(
            """SELECT COUNT(*) FROM 回测批次 b JOIN 策略 s ON s.id=b.策略_id
               WHERE COALESCE(b.开批状态,'') NOT IN ('','停用') AND s.状态 <> '停用'"""
        ).fetchone()[0]
        null_snap = conn.execute(
            "SELECT COUNT(*) FROM 回测批次 WHERE 开批状态 IS NULL"
        ).fetchone()[0]
        conn.close()
        assert counted == counts.get("回测批次")
        assert null_snap == 0
