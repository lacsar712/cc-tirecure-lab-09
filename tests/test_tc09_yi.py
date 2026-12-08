# -*- coding: utf-8 -*-
"""TC09 乙案 · 禁止失败档进可签读集合，三栏假绿必须同源转红。

三个假绿分属：
  1. 动平衡抽检栏（/api/balances 列表 + gate 联读 readiness）；
  2. 出厂签策略屏（/api/tc09/locks 签发策略读集合）；
  3. 均匀合并区齐套灯（/api/tc09/merge-zone）。
另：硫变席预挂签（/api/rheos/pre-sign）同锁拒挂。

修复前对基线必须见红：基线只有 bool(rows) 齐套占位，失败胎会被涂成可签假绿，
且 /api/tc09/* 与 /api/rheos/pre-sign 尚不存在（404）。
"""
from __future__ import annotations

BAL_NO = "BAL_-07"
BATCH = "BATC-07"
GOOD_BATCH = "BATC-YI-OK"
GOOD_BAL = "BAL-YI-OK"
REASON = "动平衡复检 BAL_-07 失败：不平衡量超阈（TC09 夹具挂红）"


def test_yi_01_merge_zone_lamp_must_be_red_not_false_green(tc09):
    """均匀合并区齐套灯：失败胎 BAL_-07/BATC-07 必须红锁，绝不可签假绿。"""
    tc09.mark_balance_failed(BAL_NO, REASON)
    token = tc09.login()

    r = tc09.call("GET", "/api/tc09/merge-zone?ref=" + BATCH, token=token)
    assert r.status == 200, f"合并区接口缺失/异常: {r.status} {r.text()}"
    rows = r.json.get("rows") or []
    row = next((x for x in rows if x.get("batch_no") == BATCH), None)
    assert row is not None, f"合并区缺 {BATCH}: {r.json}"
    assert row["lamp"] == "red", f"失败胎被涂成 {row['lamp']}（假绿）: {row}"
    assert row["locked"] is True
    assert row["signable"] is False
    assert row.get("source_no") == BAL_NO
    assert "失败" in "|".join(row.get("reasons") or [])


def test_yi_02_three_surfaces_share_one_lock_source(tc09):
    """动平衡抽检栏 / 出厂签策略屏 / 均匀合并区 / gate 阻断队列 同读一个失败锁。"""
    tc09.mark_balance_failed(BAL_NO, REASON)
    token = tc09.login()

    locks_r = tc09.call("GET", "/api/tc09/locks", token=token)
    assert locks_r.status == 200, locks_r.text()
    locks = locks_r.json
    lb = next((x for x in locks["locks"] if x.get("batch_no") == BATCH), None)
    assert lb is not None and lb["locked"] is True and lb["lamp"] == "red"
    assert lb.get("source_no") == BAL_NO
    assert BATCH not in locks.get("signable_batches", []), "失败档进入可签读集合"

    # 硫化总闸联读快照内嵌同一锁束（动平衡抽检栏/五页联读同源）
    snap_r = tc09.call("GET", "/api/gate/snapshot?ref=" + BATCH, token=token)
    assert snap_r.status == 200, snap_r.text()
    snap_lock = (snap_r.json.get("tc09") or {}).get("locks")
    assert snap_lock, "gate snapshot 未挂载 TC09 同源锁束"
    sl = next((x for x in snap_lock if x.get("batch_no") == BATCH), None)
    assert sl and sl["locked"] is True and sl.get("source_no") == BAL_NO

    # 阻断队列（各页「阻断队列」卡片）必须出现失败锁条目
    tri_r = tc09.call("GET", "/api/gate/triage", token=token)
    assert tri_r.status == 200, tri_r.text()
    items = tri_r.json.get("items") or []
    assert any(i.get("kind") == "失败锁" and BAL_NO in str(i.get("ref")) for i in items), items

    # 规程汇编文案随锁束下发（出厂签策略屏据此亮/灭徽）
    assert "失败" in str(locks.get("rule") or "")


def test_yi_03_signable_read_set_admits_good_batch_but_not_failed(tc09):
    """乙路径升正后读非失败集合：好胎可签入集，失败胎永禁入集。"""
    tc09.mark_balance_failed(BAL_NO, REASON)
    tc09.add_good_balance(GOOD_BATCH, GOOD_BAL, status="已完成")
    token = tc09.login()

    locks = tc09.call("GET", "/api/tc09/locks", token=token).json
    assert BATCH not in locks["signable_batches"]
    assert GOOD_BATCH in locks["signable_batches"]

    mz = tc09.call("GET", "/api/tc09/merge-zone", token=token).json
    grow = next(x for x in mz["rows"] if x["batch_no"] == GOOD_BATCH)
    fred = next(x for x in mz["rows"] if x["batch_no"] == BATCH)
    assert grow["lamp"] == "green" and grow["signable"] is True
    assert fred["lamp"] == "red" and fred["signable"] is False


def test_yi_04_rheology_prehang_must_be_blocked_by_same_lock(tc09):
    """硫变席对失败胎不准预挂签；同一把锁对好胎放行（证明不是全局写禁用）。"""
    tc09.mark_balance_failed(BAL_NO, REASON)
    token = tc09.login()

    r = tc09.call("POST", "/api/rheos/pre-sign",
                  {"batch_no": BATCH, "rheo_no": "RHEO-04", "note": "预挂签"}, token=token)
    assert r.status in (400, 409), f"失败胎竟可预挂签: {r.status} {r.text()}"
    assert tc09.prehangs(BATCH) == [], "失败胎预挂签落库"

    tc09.add_good_balance(GOOD_BATCH, GOOD_BAL, status="已完成")
    r2 = tc09.call("POST", "/api/rheos/pre-sign",
                   {"batch_no": GOOD_BATCH, "rheo_no": "RHEO-OK", "note": "好胎预挂"}, token=token)
    assert r2.status == 200, f"好胎预挂应放行: {r2.status} {r2.text()}"
    assert len(tc09.prehangs(GOOD_BATCH)) == 1
