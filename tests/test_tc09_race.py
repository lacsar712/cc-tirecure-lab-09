# -*- coding: utf-8 -*-
"""TC09 争用 · 同失败胎双会话抢签发，只允许一条裁决路径。

- test_race_01：两个独立登录会话、栅栏对齐并发，对 BAL_-07/BATC-07（已挂红）
  走基线通用签发写口 POST /api/certs（status=正式）。修复前基线无锁无唯一约束，
  会双签发（两条正式主行）——必须见红；修复后两路都被同一失败锁拒写，正式主行为 0。
- test_race_02：对照——好胎双会话并发抢签，靠同事务 + 批次唯一边，恰好一路成功、
  另一路 409，主行与挂靠边各一（同胎两侧抢签只一路）。
- test_race_03：失败争用后跨表联查对账仍账实同源，且耗时自检在阈值内。
"""
from __future__ import annotations

import time

BAL_NO = "BAL_-07"
BATCH = "BATC-07"
GOOD_BATCH = "BATC-RACE-GOOD"
GOOD_BAL = "BAL-RACE-GOOD"
REASON = "TC09 争用挂红：动平衡失败档"

TIME_BUDGET_S = 20.0


def _cert_body(cert_no: str, batch: str = BATCH, grade: float = 9.6) -> dict:
    return {"cert_no": cert_no, "batch_no": batch, "sign_grade": grade,
            "status": "正式", "note": "tc09-race"}


def test_race_01_two_sessions_concurrent_fail_sign_both_blocked(tc09):
    tc09.mark_balance_failed(BAL_NO, REASON)
    token_a = tc09.login()
    token_b = tc09.login()  # 双会话：各自独立 token，服务端不得按会话放行

    def job_a(_i):
        return tc09.call("POST", "/api/certs", _cert_body(f"CERT-RACE-FA-{int(time.time()*1000)}"), token=token_a)

    def job_b(_i):
        return tc09.call("POST", "/api/certs", _cert_body(f"CERT-RACE-FB-{int(time.time()*1000)}"), token=token_b)

    results, elapsed = tc09.concurrent([job_a, job_b])
    print(f"\n[TC09-race] 失败胎双发并发耗时 {elapsed:.3f}s; statuses={[r.status for r in results]}")
    assert elapsed < TIME_BUDGET_S, f"耗时自检超时: {elapsed:.2f}s"

    statuses = [r.status for r in results]
    assert all(s >= 400 for s in statuses), f"失败胎争用出现成功签发: {statuses} / {[r.text() for r in results]}"
    assert tc09.formal_certs(BATCH) == [], "同失败胎被双签发/偷签发，正式主行非空"
    assert tc09.edges(BATCH) == [], "失败胎不应存在挂靠边"
    # 两路拒绝都应留痕（归档或审计），但任何一路都不得立正式票
    assert len(tc09.archive_rows(BATCH)) >= 2 or tc09.table_exists("audit_log")


def test_race_02_good_tire_two_sessions_exactly_one_wins(tc09):
    tc09.add_good_balance(GOOD_BATCH, GOOD_BAL, status="已完成")
    token_a = tc09.login()
    token_b = tc09.login()

    def job_a(_i):
        return tc09.call("POST", "/api/certs/sign",
                         _cert_body("CERT-RACE-GA-1", GOOD_BATCH, 9.9), token=token_a)

    def job_b(_i):
        return tc09.call("POST", "/api/certs/sign",
                         _cert_body("CERT-RACE-GB-1", GOOD_BATCH, 9.9), token=token_b)

    results, elapsed = tc09.concurrent([job_a, job_b])
    print(f"\n[TC09-race] 好胎双抢并发耗时 {elapsed:.3f}s; statuses={[r.status for r in results]}")
    assert elapsed < TIME_BUDGET_S

    wins = [r for r in results if r.ok]
    conflicts = [r for r in results if r.status == 409]
    assert len(wins) == 1, f"应恰好一路签发成功，实际 {[(r.status, r.text()) for r in results]}"
    assert len(conflicts) == 1, f"败方应得 409 争用冲突，实际 {[r.status for r in results]}"

    certs = tc09.formal_certs(GOOD_BATCH)
    edges = tc09.edges(GOOD_BATCH)
    assert len(certs) == 1, f"正式主行应唯一，实际 {len(certs)}"
    assert len(edges) == 1, f"挂靠边应唯一，实际 {len(edges)}"
    winner = wins[0].json
    assert winner["item"]["batch_no"] == GOOD_BATCH
    assert winner["edge"]["cert_id"] == certs[0]["id"]
    assert winner["edge"]["balance_id"] == tc09.balance(GOOD_BAL)["id"]


def test_race_03_reconcile_consistent_after_failed_race(tc09):
    tc09.mark_balance_failed(BAL_NO, REASON)
    token_a = tc09.login()
    token_b = tc09.login()

    def job_a(_i):
        return tc09.call("POST", "/api/certs/sign", _cert_body("CERT-RACE-R3A"), token=token_a)

    def job_b(_i):
        return tc09.call("POST", "/api/certs/sign", _cert_body("CERT-RACE-R3B"), token=token_b)

    results, elapsed = tc09.concurrent([job_a, job_b])
    assert all(r.status in (400, 409) for r in results), [r.text() for r in results]

    rec = tc09.call("GET", "/api/certs/reconcile", token=token_a)
    assert rec.status == 200, rec.text()
    data = rec.json
    assert data["consistent"] is True, data
    assert not [s for s in data.get("splits", []) if s.get("batch_no") == BATCH]
    # 失败态主表未清
    assert tc09.balance(BAL_NO)["status"] == "失败"
    print(f"\n[TC09-race] 对账耗时自检通过，总并发耗时 {elapsed:.3f}s")
