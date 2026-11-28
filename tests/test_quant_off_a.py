# -*- coding: utf-8 -*-
"""失败测甲：停用策仍落批，先红。"""
import pytest

pytestmark = pytest.mark.asyncio


async def test_disabled_strategy_batch_is_rejected(client, off_incident):
    sid = off_incident["strategy_id"]
    resp = await client.post(
        "/api/backtest/run",
        json={"strategy_id": sid, "symbol_id": 1, "capital": 500000},
    )
    assert resp.status_code == 400
    body = await resp.get_json()
    assert body.get("ok") is False
    reason = body.get("error") or body.get("message") or ""
    assert "停用" in reason

    batches = await client.get("/api/backtest/batches")
    assert (await batches.get_json()).get("items") == []

    overview = await client.get("/api/overview")
    counts = (await overview.get_json()).get("counts") or {}
    assert counts.get("回测批次") == 0
    assert counts.get("回测脏批") == 0
