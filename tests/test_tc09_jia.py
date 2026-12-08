# -*- coding: utf-8 -*-
"""TC09 甲案 · 失败档同事务拒写签发主行与动平衡挂靠边。

场景：动平衡复检 BAL_-07（批号 BATC-07）已落「失败」档并钉死原因。
验收（本文件全部为验收断言；修复前对基线必须见红）：

1. 既有签发写口（POST /api/certs，status=正式）也必须拒写——不能只堵新按钮；
2. 专用签发口 POST /api/certs/sign 在同一事务内拒绝：cure_cert 正式主行、
   cert_balance_edge 挂靠边都不得落库，拒绝进只读归档；
3. 失败原因钉在动平衡详情（note/fail_reason），失败态不被签发尝试清掉；
4. 主表 ⋈ 签章边跨表对账账实同源，无「正式主行在、动平衡仍失败」的分裂。
"""
from __future__ import annotations

BAL_NO = "BAL_-07"
BATCH = "BATC-07"
REASON = "残留不平衡量 18.6 g·mm 超过限值 12.0 g·mm（TC09 夹具挂红）"


def sign_body(cert_no: str, status: str = "正式", grade: float = 9.6, note: str = "tc09-jia") -> dict:
    return {
        "cert_no": cert_no,
        "batch_no": BATCH,
        "sign_grade": grade,
        "status": status,
        "note": note,
    }


def test_jia_01_red_repro_ledger_port_must_not_establish_formal_main_row(tc09):
    """先挂红（夹具），再走基线既有的通用写入口点「正式签发」——基线此处会立主行。"""
    bal = tc09.mark_balance_failed(BAL_NO, REASON)
    assert bal["status"] == "失败"

    token = tc09.login()
    r = tc09.call("POST", "/api/certs", sign_body("CERT-JIA-RED-1"), token=token)

    # 甲案铁律：失败档禁签发，任何签发写口都必须 4xx 拒写
    assert r.status >= 400, f"失败档竟签发成功 status={r.status} body={r.text()}"
    assert tc09.formal_certs(BATCH) == [], "失败动平衡名下出现正式签主行（账实分裂）"
    assert tc09.balance(BAL_NO)["status"] == "失败", "签发尝试不得清掉动平衡失败态"


def test_jia_02_sign_endpoint_rejects_atomically_no_main_no_edge(tc09):
    """甲案：同事务拒写签发主行与动平衡挂靠边；拒绝沉只读归档并给出失败锁码。"""
    tc09.mark_balance_failed(BAL_NO, REASON)
    token = tc09.login()

    r = tc09.call("POST", "/api/certs/sign", sign_body("CERT-JIA-A-1"), token=token)
    assert r.status in (400, 409), f"期望 400/409 拒写，实际 {r.status}: {r.text()}"
    assert r.json is not None, r.text()
    assert r.json.get("code") == "FAIL_LOCK", f"应回 FAIL_LOCK 锁码，实际 {r.json}"
    assert "失败" in (r.json.get("error") or ""), f"错误文案须钉失败原因: {r.json}"
    assert (r.json.get("lock") or {}).get("locked") is True

    # 主行、边均不得落库（同事务回滚语义）
    assert tc09.formal_certs(BATCH) == [], "签发主行被写入"
    assert tc09.edges(BATCH) == [], "动平衡挂靠边被写入"

    # 失败签沉只读归档（不是静默丢弃，更不是正式票）
    arc = tc09.archive_rows(BATCH)
    assert arc, "拒绝签发应写入 sign_archive 只读归档"
    assert any("失败" in (a.get("reason") or "") for a in arc)

    # 跨表联查对账：账实同源、无分裂
    rec = tc09.call("GET", "/api/certs/reconcile", token=token)
    assert rec.status == 200, rec.text()
    data = rec.json
    assert data.get("consistent") is True, f"对账不一致: {data}"
    assert not [s for s in data.get("splits", []) if s.get("batch_no") == BATCH], data


def test_jia_03_failure_reason_pinned_in_balance_detail_and_failure_kept(tc09):
    """失败原因钉在动平衡详情；再次偷签发后失败态仍未清。"""
    tc09.mark_balance_failed(BAL_NO, REASON)
    token = tc09.login()

    r = tc09.call("GET", "/api/balances", token=token)
    assert r.status == 200, r.text()
    bal = next((x for x in r.json["items"] if x.get("bal_no") == BAL_NO), None)
    assert bal is not None, "动平衡列表缺 BAL_-07"
    assert bal["status"] == "失败"
    blob = "|".join(str(bal.get(k) or "") for k in ("note", "fail_reason"))
    assert "18.6" in blob and "12.0" in blob, f"失败原因未钉在详情: {blob}"

    # 换一个 cert_no 再偷签一次，依旧拒、依旧红
    r2 = tc09.call("POST", "/api/certs", sign_body("CERT-JIA-A-2"), token=token)
    assert r2.status >= 400, f"二次偷签竟成功: {r2.text()}"
    assert tc09.formal_certs(BATCH) == []
    assert tc09.balance(BAL_NO)["status"] == "失败"
    assert tc09.balance(BAL_NO).get("fail_reason") or "18.6" in str(tc09.balance(BAL_NO).get("note") or "")
