# -*- coding: utf-8 -*-
import json
import sqlite3
from pathlib import Path

import pytest_asyncio

ROOT = Path(__file__).resolve().parents[1]
INCIDENT_FILE = ROOT / "fixtures" / "quant_off_incident.json"


def incident_case(key: str = "停用策开批") -> dict:
    """读取夹具事故：键「停用策开批」。"""
    data = json.loads(INCIDENT_FILE.read_text(encoding="utf-8"))
    return data["cases"][key]


@pytest_asyncio.fixture
async def client(tmp_path, monkeypatch):
    db_file = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    from app.db import init_db
    from app.seed import seed_database

    init_db(str(db_file))
    seed_database(str(db_file))
    from app.main import app as quart_app

    async with quart_app.test_client() as c:
        yield c


@pytest_asyncio.fixture
async def off_incident(client):
    """按夹具造事故：先登记就绪策略，再停用；返回可复现的停用策。"""
    from app.config import Config

    case = incident_case("停用策开批")
    base = (await client.post("/api/login", json={"username": "admin", "password": "123456"}))
    assert base.status_code == 200
    resp = await client.post(
        "/api/strategies",
        json={
            "name": case["策略"]["名称"],
            "note": case["策略"]["说明"],
            "params": case["策略"]["参数匣"],
            "status": "就绪",
        },
    )
    assert resp.status_code == 201
    item = await resp.get_json()
    sid = item["id"]
    off = await client.put(f"/api/strategies/{sid}", json={"status": case["策略"]["状态"]})
    assert off.status_code == 200
    return {"case": case, "strategy_id": sid, "db_path": Config.database(), "batch_code": f"BT-OFF-{sid}"}


def insert_completed_batch(db_path: str, strategy_id: int, **overrides) -> int:
    """直写一条“已完成且全胜”的批，模拟停用时落成的脏批（无开批状态指纹）。"""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    if overrides.get("运行时刻") is None:
        cur = conn.execute(
            """INSERT INTO 回测批次 (批次号, 策略_id, 品种_id, 起始资金, 结束资金,
                                     状态, 胜率, 最大回撤, 运行时刻)
               VALUES (?,?,?,?,?,?,?,?, datetime('now','+1 minute'))""",
            (
                overrides.get("批次号", "BT-DIRTY-1"),
                strategy_id,
                overrides.get("品种_id", 1),
                overrides.get("起始资金", 500000.0),
                overrides.get("结束资金", 9999999.0),
                overrides.get("状态", "完成"),
                overrides.get("胜率", 1.0),
                overrides.get("最大回撤", 0.0),
            ),
        )
    else:
        cur = conn.execute(
            """INSERT INTO 回测批次 (批次号, 策略_id, 品种_id, 起始资金, 结束资金,
                                     状态, 胜率, 最大回撤, 运行时刻)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                overrides.get("批次号", "BT-DIRTY-1"),
                strategy_id,
                overrides.get("品种_id", 1),
                overrides.get("起始资金", 500000.0),
                overrides.get("结束资金", 9999999.0),
                overrides.get("状态", "完成"),
                overrides.get("胜率", 1.0),
                overrides.get("最大回撤", 0.0),
                overrides["运行时刻"],
            ),
        )
    bid = cur.lastrowid
    conn.execute(
        """INSERT INTO 权益点 (回测批次_id, 序号, 时间, 净值, 持仓市值)
           VALUES (?,?,?,?,?)""",
        (bid, 1, "2024-03-01", 9999999.0, 0.0),
    )
    conn.commit()
    conn.close()
    return bid
