# -*- coding: utf-8 -*-
"""联读门闩 · 轮胎硫化台。"""
from __future__ import annotations
from typing import Any
from db import connect


def snapshot(ref: str = "") -> dict[str, Any]:
    with connect() as conn:
        packs = {
        "greens": conn.execute("SELECT * FROM green_tire ORDER BY id DESC LIMIT 8").fetchall(),
        "batches": conn.execute("SELECT * FROM cure_batch ORDER BY id DESC LIMIT 8").fetchall(),
        "curves": conn.execute("SELECT * FROM press_curve ORDER BY id DESC LIMIT 8").fetchall(),
        "rheos": conn.execute("SELECT * FROM rheometer_point ORDER BY id DESC LIMIT 8").fetchall(),
        "cools": conn.execute("SELECT * FROM demold_cool ORDER BY id DESC LIMIT 8").fetchall(),
        "unifys": conn.execute("SELECT * FROM uniformity_check ORDER BY id DESC LIMIT 8").fetchall(),
        "balances": conn.execute("SELECT * FROM balance_recheck ORDER BY id DESC LIMIT 8").fetchall(),
        "certs": conn.execute("SELECT * FROM cure_cert ORDER BY id DESC LIMIT 8").fetchall(),
        }
    out = {k: [dict(r) for r in rows] for k, rows in packs.items()}
    checks = []
    for k, rows in out.items():
        ok = bool(rows)
        checks.append({
            "title": k,
            "ok": ok,
            "detail": ("已有记录" if ok else "尚无记录") + (f" · 引用={ref}" if ref else ""),
        })
    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "rules": rules_bundle(),
        "readiness": {
            "summary_zh": "联读齐套概览（基线占位，功能题再钉门闩）",
            "checks": checks,
        },
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"]:
            items.append({"kind": "缺册", "ref": c["title"], "text": c["detail"]})
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试硫", "试排", "试压", "试灰", "试酸", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {"title": '轮胎硫化台', "triage": t, "chain": '生胎入模 → 硫化批 → 温压曲线 → 硫变仪读点 → 出模冷却 → 均匀性测 → 动平衡复检 → 出厂硫化签', "rules": rules_bundle()}
