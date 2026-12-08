# -*- coding: utf-8 -*-
"""联读门闩 · 轮胎硫化台。"""
from __future__ import annotations
from typing import Any
from db import connect
from services import tc09_lock

# TC09 五页同源：gate 快照里的中文工序标题（供前端阻断卡片直接渲染）
TC09_SURFACE_TITLES = {
    "balances": "动平衡抽检栏",
    "certs": "出厂签策略屏",
    "unifys": "均匀合并区",
    "rheos": "硫变席预挂签",
    "cools": "出模冷却",
    "greens": "生胎入模",
}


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
            "title": TC09_SURFACE_TITLES.get(k, k),
            "table_key": k,
            "ok": ok,
            "detail": ("已有记录" if ok else "尚无记录") + (f" · 引用={ref}" if ref else ""),
        })
    # TC09：硫化总闸联读内嵌统一失败锁束——动平衡抽检栏/出厂签策略屏/均匀合并区同源。
    tc09_bundle = tc09_lock.locks_bundle(ref or "")
    locked_n = len(tc09_bundle.get("locked_batches") or [])
    if locked_n:
        checks.append({
            "title": "TC09 失败锁",
            "table_key": "tc09_locks",
            "ok": False,
            "detail": f"{locked_n} 个批号落失败档：禁止签发/预挂，禁止进入可签读集合",
        })
    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "rules": rules_bundle(),
        "tc09": tc09_bundle,
        "readiness": {
            "summary_zh": ("联读齐套概览：TC09 失败锁已挂载，失败档红锁优先"
                           if locked_n else "联读齐套概览：TC09 同源失败锁已挂载"),
            "checks": checks,
        },
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"]:
            items.append({"kind": "缺册", "ref": c.get("table_key") or c["title"], "text": c["detail"]})
    # TC09 失败锁阻断队列：每个红锁批号一条，ref 钉住动平衡单号（如 BAL_-07）
    for lock in (snap.get("tc09") or {}).get("locks", []):
        if lock.get("locked"):
            ref_no = lock.get("source_no") or lock.get("batch_no")
            items.append({
                "kind": "失败锁",
                "ref": ref_no,
                "batch_no": lock.get("batch_no"),
                "lamp": lock.get("lamp"),
                "text": "；".join(lock.get("reasons") or []) or tc09_lock.RULE_TEXT,
                "surfaces": ["动平衡抽检栏", "出厂签策略屏", "均匀合并区", "硫变席"],
            })
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试硫", "试排", "试压", "试灰", "试酸", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {"title": '轮胎硫化台', "triage": t, "chain": '生胎入模 → 硫化批 → 温压曲线 → 硫变仪读点 → 出模冷却 → 均匀性测 → 动平衡复检 → 出厂硫化签', "rules": rules_bundle()}
