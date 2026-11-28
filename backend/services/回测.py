"""回测批调度与权益曲线写入。

停用策略联拒：开批以单条 INSERT ... SELECT 原子读启用策集合，
停用位与落批同刻判定；停用轨写拦截账册，启用轨与现行表双写。
脏批指纹（开批状态缺失或停用）在读取时沉入冷档，现行表只读启用段。
"""
from __future__ import annotations

import random
from datetime import datetime

from app.config import Config
from app.db import rows_to_list

from services import 品种 as sym_svc
from services import 策略 as strat_svc
from services import 风控 as risk_svc

DIRTY_NO_FINGERPRINT = "停用策略联拒：脏批无开批指纹，拒回刷，已沉冷档"
DIRTY_STOPPED_AT_OPEN = "停用策略联拒开批：开批时策略已停用，脏批已沉冷档"


def _batch_code() -> str:
    return "BT" + datetime.now().strftime("%Y%m%d%H%M%S%f") + str(random.randint(100, 999))


def reject_reason(strategy_name: str) -> str:
    return f"停用策略联拒开批：策略「{strategy_name}」已停用，已拒"


def _write_rejection(conn, strategy_id, symbol_id, batch_code, reason) -> None:
    """停用轨：联拒账册写出「停用已拒」。"""
    conn.execute(
        """INSERT INTO 回测拦截账 (策略_id, 品种_id, 批次号, 拒因)
           VALUES (?,?,?,?)""",
        (strategy_id, symbol_id, batch_code, reason),
    )


def _write_admission(conn, bid: int, code: str, strategy_id: int, symbol_id: int, snapshot: str) -> None:
    """启用轨：开批账与现行表同票双写。"""
    conn.execute(
        """INSERT OR IGNORE INTO 回测开批账
               (回测批次_id, 批次号, 策略_id, 品种_id, 开批状态)
           VALUES (?,?,?,?,?)""",
        (bid, code, strategy_id, symbol_id, snapshot),
    )


def sink_dirty_batches(conn) -> int:
    """按指纹识别脏批：沉冷档，现行表只留启用段语义。幂等，可重复回刷。"""
    rows = conn.execute(
        """SELECT id, 批次号, 策略_id, 品种_id, 起始资金, 结束资金,
                  状态, 胜率, 最大回撤, 运行时刻, 开批状态, COALESCE(脏批,0) AS 脏批
           FROM 回测批次
           WHERE COALESCE(脏批,0)=0
             AND (开批状态 IS NULL OR 开批状态 = ?)""",
        (strat_svc.STOPPED_STATUS,),
    ).fetchall()
    sunk = 0
    for r in rows:
        reason = DIRTY_NO_FINGERPRINT if r["开批状态"] is None else DIRTY_STOPPED_AT_OPEN
        conn.execute(
            """INSERT OR IGNORE INTO 回测冷档
                   (回测批次_id, 批次号, 策略_id, 品种_id, 起始资金, 结束资金,
                    原状态, 原胜率, 原最大回撤, 运行时刻, 拒因)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                r["id"], r["批次号"], r["策略_id"], r["品种_id"], r["起始资金"],
                r["结束资金"], r["状态"], r["胜率"], r["最大回撤"], r["运行时刻"], reason,
            ),
        )
        conn.execute(
            """UPDATE 回测批次
               SET 脏批=1, 状态='脏批', 胜率=NULL, 拒因=?, 沉档时刻=datetime('now')
               WHERE id=? AND COALESCE(脏批,0)=0""",
            (reason, r["id"]),
        )
        exists = conn.execute(
            "SELECT 1 FROM 回测拦截账 WHERE 批次号=? AND 拒因=?", (r["批次号"], reason)
        ).fetchone()
        if not exists:
            _write_rejection(conn, r["策略_id"], r["品种_id"], r["批次号"], reason)
        sunk += 1
    return sunk


def _counts_as_admitted(row: dict, has_admission: bool) -> bool:
    """计入统计的唯一判定：非脏、有准入账、开批指纹非停用、策略现仍启用。"""
    return bool(
        has_admission
        and not row.get("脏批")
        and (row.get("开批状态") or "") not in ("", strat_svc.STOPPED_STATUS)
        and row.get("策略状态") != strat_svc.STOPPED_STATUS
    )


def list_batches(conn) -> list[dict]:
    sink_dirty_batches(conn)
    cur = conn.execute(
        """SELECT b.id, b.批次号, b.策略_id, b.品种_id, b.起始资金, b.结束资金,
                  b.状态, b.胜率, b.最大回撤, b.运行时刻, b.开批状态,
                  COALESCE(b.脏批,0) AS 脏批, b.拒因, b.沉档时刻,
                  s.名称 AS 策略名, s.状态 AS 策略状态, p.代码 AS 品种代码,
                  CASE WHEN a.id IS NULL THEN 0 ELSE 1 END AS 有准入账
           FROM 回测批次 b
           JOIN 策略 s ON s.id = b.策略_id
           JOIN 品种 p ON p.id = b.品种_id
           LEFT JOIN 回测开批账 a ON a.回测批次_id = b.id
           ORDER BY b.id DESC"""
    )
    items = rows_to_list(cur)
    for it in items:
        admitted = bool(it.pop("有准入账", 0))
        it["脏批"] = bool(it.get("脏批"))
        it["计入统计"] = _counts_as_admitted(it, admitted)
    return items


def batch_detail(conn, batch_id: int) -> dict | None:
    sink_dirty_batches(conn)
    row = conn.execute(
        """SELECT b.*, s.名称 AS 策略名, s.状态 AS 策略状态, p.代码 AS 品种代码,
                  CASE WHEN a.id IS NULL THEN 0 ELSE 1 END AS 有准入账
           FROM 回测批次 b
           JOIN 策略 s ON s.id = b.策略_id
           JOIN 品种 p ON p.id = b.品种_id
           LEFT JOIN 回测开批账 a ON a.回测批次_id = b.id
           WHERE b.id=?""",
        (batch_id,),
    ).fetchone()
    if not row:
        return None
    d = {k: row[k] for k in row.keys()}
    admitted = bool(d.pop("有准入账", 0))
    d["脏批"] = bool(d.get("脏批"))
    d["计入统计"] = _counts_as_admitted(d, admitted)
    if not d.get("拒因") and d["脏批"]:
        d["拒因"] = DIRTY_NO_FINGERPRINT if d.get("开批状态") is None else DIRTY_STOPPED_AT_OPEN
    return d


def list_rejections(conn, limit: int = 80) -> list[dict]:
    cur = conn.execute(
        """SELECT id, 策略_id, 品种_id, 批次号, 拒因, 请求时刻
           FROM 回测拦截账 ORDER BY id DESC LIMIT ?""",
        (limit,),
    )
    return rows_to_list(cur)


def batch_stats(conn) -> dict:
    """统计只读启用段；脏批单列，不入统计。

    启用段计数与开批账册联查同票：只认有准入账、开批状态非停用、
    且策略当前仍启用的批。
    """
    sink_dirty_batches(conn)
    counted = conn.execute(
        """SELECT COUNT(*) c
           FROM 回测批次 b
           JOIN 回测开批账 a ON a.回测批次_id = b.id
           JOIN 策略 s ON s.id = b.策略_id
           WHERE COALESCE(b.脏批,0)=0
             AND a.开批状态 NOT IN ('', ?)
             AND s.状态 <> ?""",
        (strat_svc.STOPPED_STATUS, strat_svc.STOPPED_STATUS),
    ).fetchone()["c"]
    dirty = conn.execute(
        "SELECT COUNT(*) c FROM 回测批次 WHERE COALESCE(脏批,0)=1"
    ).fetchone()["c"]
    rejected = conn.execute("SELECT COUNT(*) c FROM 回测拦截账").fetchone()["c"]
    return {"回测批次": counted, "回测脏批": dirty, "回测拦截": rejected}


def run_backtest_batch(conn, strategy_id: int, symbol_id: int, capital: float | None = None) -> dict:
    strat = strat_svc.get_strategy(conn, strategy_id)
    sym = sym_svc.get_symbol(conn, symbol_id)
    if not strat or not sym:
        return {"ok": False, "error": "策略或品种不存在"}
    bars = sym_svc.list_klines(conn, symbol_id, limit=200)
    if len(bars) < 10:
        return {"ok": False, "error": "K线样本不足，请先装载品种"}
    start_cap = float(capital or Config.DEFAULT_CAPITAL)
    code = _batch_code()
    # 停用位与落批同刻判定：读启用策集合与插入在同一语句内完成。
    cur = conn.execute(
        """INSERT INTO 回测批次 (批次号, 策略_id, 品种_id, 起始资金, 状态, 开批状态)
           SELECT ?, s.id, ?, ?, '运行中', s.状态
           FROM 策略 s
           WHERE s.id=? AND s.状态 <> ?""",
        (code, symbol_id, start_cap, strategy_id, strat_svc.STOPPED_STATUS),
    )
    if cur.rowcount == 0:
        strat = strat_svc.get_strategy(conn, strategy_id) or strat
        reason = reject_reason(strat.get("名称", str(strategy_id)))
        _write_rejection(conn, strategy_id, symbol_id, code, reason)
        risk_svc.raise_alert(
            conn, "拦截", "停用联拒", reason, f"策略#{strategy_id} 请求开批，停用位联拒"
        )
        return {"ok": False, "error": reason, "拒因": reason, "停用已拒": True}
    bid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    # 指纹取落批行上的开批状态，避免与并发停用交错时快照失真
    row = conn.execute("SELECT 开批状态 FROM 回测批次 WHERE id=?", (bid,)).fetchone()
    snapshot = (row["开批状态"] if row else "") or ""
    if snapshot == strat_svc.STOPPED_STATUS:
        reason = reject_reason(strat.get("名称", str(strategy_id)))
        conn.execute(
            """UPDATE 回测批次 SET 脏批=1, 状态='脏批', 胜率=NULL, 拒因=?, 沉档时刻=datetime('now')
               WHERE id=?""",
            (reason, bid),
        )
        _write_rejection(conn, strategy_id, symbol_id, code, reason)
        risk_svc.raise_alert(
            conn, "拦截", "停用联拒", reason, f"策略#{strategy_id} 请求开批，停用位联拒"
        )
        return {"ok": False, "error": reason, "拒因": reason, "停用已拒": True}
    _write_admission(conn, bid, code, strategy_id, symbol_id, snapshot)
    equity = start_cap
    peak = start_cap
    max_dd = 0.0
    wins = 0
    trades = 0
    params = strat.get("参数对象") or {}
    fast = int(params.get("fast", 5))
    slow = int(params.get("slow", 20))
    closes = [b["收"] for b in bars]
    for i in range(len(closes)):
        if i >= slow and i > 0:
            ma_f = sum(closes[i - fast : i]) / fast
            ma_s = sum(closes[i - slow : i]) / slow
            signal = 1 if ma_f > ma_s else -1
            ret = (closes[i] - closes[i - 1]) / closes[i - 1] * signal
            equity *= 1 + ret * 0.35
            trades += 1
            if ret > 0:
                wins += 1
        peak = max(peak, equity)
        dd = (peak - equity) / peak if peak else 0
        max_dd = max(max_dd, dd)
        conn.execute(
            """INSERT INTO 权益点 (回测批次_id, 序号, 时间, 净值, 持仓市值)
               VALUES (?,?,?,?,?)""",
            (bid, i + 1, bars[i]["时间"], round(equity, 2), round(equity * 0.3, 2)),
        )
    win_rate = (wins / trades) if trades else 0
    conn.execute(
        """UPDATE 回测批次 SET 结束资金=?, 状态='完成', 胜率=?, 最大回撤=? WHERE id=?""",
        (round(equity, 2), round(win_rate, 4), round(max_dd, 4), bid),
    )
    return {
        "ok": True,
        "batch_id": bid,
        "batch_code": code,
        "start_capital": start_cap,
        "end_capital": round(equity, 2),
        "win_rate": round(win_rate, 4),
        "max_drawdown": round(max_dd, 4),
    }


def batch_equity_curve(conn, batch_id: int) -> list[dict]:
    cur = conn.execute(
        """SELECT 序号, 时间, 净值, 持仓市值 FROM 权益点
           WHERE 回测批次_id=? ORDER BY 序号""",
        (batch_id,),
    )
    return rows_to_list(cur)
