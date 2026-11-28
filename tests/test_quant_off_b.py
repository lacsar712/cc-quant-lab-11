# -*- coding: utf-8 -*-
"""失败测乙：回测把脏批误标启用绿，再红。"""
import pytest

from tests.conftest import insert_completed_batch

pytestmark = pytest.mark.asyncio


async def test_dirty_batch_not_counted_as_green(client, off_incident):
    sid = off_incident["strategy_id"]
    insert_completed_batch(off_incident["db_path"], sid, 批次号="BT-DIRTY-A")

    resp = await client.get("/api/backtest/batches")
    assert resp.status_code == 200
    items = (await resp.get_json()).get("items") or []
    # 不隐藏：脏批仍在列表，但必须标脏，且不得带“完成/绿”统计语义
    dirty = [b for b in items if b.get("批次号") == "BT-DIRTY-A"]
    assert len(dirty) == 1
    assert dirty[0].get("脏批") is True
    assert dirty[0].get("计入统计") is False
    assert dirty[0].get("状态") != "完成"
    assert dirty[0].get("胜率") is None

    detail = await client.get(f"/api/backtest/batches/{dirty[0]['id']}")
    assert detail.status_code == 200
    detail_json = await detail.get_json()
    assert "停用" in (detail_json.get("拒因") or "")

    overview = await client.get("/api/overview")
    counts = (await overview.get_json()).get("counts") or {}
    # 统计只读启用段
    assert counts.get("回测批次") == 0
    assert counts.get("回测脏批") == 1
