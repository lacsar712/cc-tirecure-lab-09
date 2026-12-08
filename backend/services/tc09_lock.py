# -*- coding: utf-8 -*-
"""TC09 统一失败锁 · 动平衡失败档禁签发（甲案同事务 + 乙案读集合同源）。

唯一事实源：``balance_recheck``（按 ``batch_no`` 挂靠，``BAL_-07`` 为题眼），
并汇总主链各批次表的「失败」档。三条铁律：

1. 写口（certs 通用写口/状态口、``POST /api/certs/sign``、硫变预挂签）
   必须经过 :func:`sign_formal` / :func:`prehang_sign`；失败锁在
   ``BEGIN IMMEDIATE`` 事务内重读判定，拒写签发主行与动平衡挂靠边，
   正式签章零改，拒绝尝试沉 ``sign_archive`` 只读归档。
2. 读集合（:func:`locks_bundle` / :func:`merge_zone`）只从同一锁束派生，
   失败档 ``lamp=red / signable=False``，禁止进入可签读集合。
3. :func:`reconcile` 跨表联查 ``cure_cert ⋈ cert_balance_edge ⋈
   balance_recheck``，任何「正式主行在而动平衡仍失败 / 主行无边 / 边无主行」
   都是账实分裂。

争用安全：事务内先查既有正式签/边，外加 ``ux_cert_formal_batch`` 与
``ux_cert_edge_batch`` 两个部分/唯一索引兜底，同胎双抢只一路。
"""
from __future__ import annotations

import json
import secrets
import sqlite3
from typing import Any

import db
from db import audit, now_iso

PRODUCT = "cc-tirecure-lab"
FAIL_STATUS = "失败"
SIGN_STATUSES = {"正式", "已签发"}
# 动平衡复检视为「通过、可进入签发读集合」的终态
BALANCE_PASS_STATUSES = {"已完成", "正式", "已签发", "已封"}

RULE_TEXT = (
    "动平衡复检落「失败」档即触发失败锁：出厂硫化签主行与动平衡挂靠边同事务拒写，"
    "硫变席不得预挂签；失败档禁止进入可签读集合，失败签沉只读归档。"
)

# 主链上带 batch_no 的表：(表名, 单号列, 工序名)。动平衡为权威锁，单独优先处理。
CHAIN_BATCH_TABLES: list[tuple[str, str, str]] = [
    ("cure_batch", "batch_no", "硫化批"),
    ("press_curve", "curve_no", "温压曲线"),
    ("rheometer_point", "rheo_no", "硫变仪读点"),
    ("demold_cool", "cool_no", "出模冷却"),
    ("uniformity_check", "uni_no", "均匀性测"),
    ("balance_recheck", "bal_no", "动平衡复检"),
    ("cure_cert", "cert_no", "出厂硫化签"),
]
CHAIN_STEP_KEYS = {
    "cure_batch": "batches",
    "press_curve": "curves",
    "rheometer_point": "rheos",
    "demold_cool": "cools",
    "uniformity_check": "unifys",
    "balance_recheck": "balances",
    "cure_cert": "certs",
}
CHAIN_TITLE_ZH = {t: title for t, _no, title in CHAIN_BATCH_TABLES}


class LockRejected(ValueError):
    """失败锁/争用拒写；HTTP 层映射为 409（参数校验类仍走 400）。"""

    def __init__(self, message: str, *, code: str = "FAIL_LOCK", status: int = 409,
                 lock: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.status = status
        self.lock = lock or {}


def _connect() -> sqlite3.Connection:
    # 必须经 db 模块的 connect() 取连接：测试夹具会 monkeypatch db.DATA/db.DB_PATH，
    # 直接 `from db import DB_PATH` 会把首测路径静态绑死，造成跨用例串库。
    return db.connect()


def _dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


# ---------------------------------------------------------------------------
# 读模型：同一把失败锁
# ---------------------------------------------------------------------------

def balance_for_batch(conn: sqlite3.Connection, batch_no: str,
                      bal_no: str | None = None) -> dict[str, Any] | None:
    if bal_no:
        row = conn.execute(
            "SELECT * FROM balance_recheck WHERE bal_no=? ORDER BY id DESC LIMIT 1",
            (bal_no,),
        ).fetchone()
        if row:
            return _dict(row)
    row = conn.execute(
        "SELECT * FROM balance_recheck WHERE batch_no=? ORDER BY id DESC LIMIT 1",
        (batch_no,),
    ).fetchone()
    return _dict(row)


def chain_failure_rows(conn: sqlite3.Connection, batch_no: str) -> list[dict[str, Any]]:
    """同批号在主链各表中处于「失败」档的记录（动平衡行也在其中）。"""
    out: list[dict[str, Any]] = []
    for table, no_col, title in CHAIN_BATCH_TABLES:
        rows = conn.execute(
            f"SELECT * FROM {table} WHERE batch_no=? AND status=?",
            (batch_no, FAIL_STATUS),
        ).fetchall()
        for r in rows:
            d = _dict(r) or {}
            out.append({
                "table": table,
                "step": CHAIN_STEP_KEYS.get(table, table),
                "title": title,
                "id": d.get("id"),
                "no": d.get(no_col) or d.get("batch_no"),
                "status": FAIL_STATUS,
                "note": d.get("note") or "",
                "fail_reason": d.get("fail_reason") if "fail_reason" in d else None,
            })
    return out


def lock_for_batch(conn: sqlite3.Connection, batch_no: str) -> dict[str, Any]:
    """计算某批号的同源失败锁状态（写口事务内与读模型共用）。"""
    bal = balance_for_batch(conn, batch_no)
    fails = chain_failure_rows(conn, batch_no)
    bal_failed = bool(bal and str(bal.get("status") or "") == FAIL_STATUS)

    reasons: list[str] = []
    source: dict[str, Any] | None = None

    if bal_failed and bal is not None:
        reason = str(bal.get("fail_reason") or bal.get("note") or "").strip()
        reason = reason.replace("[失败原因]", "").strip(" ｜|")
        reasons.append(
            f"动平衡复检 {bal.get('bal_no')} 已落失败档" + (f"：{reason}" if reason else "")
        )
        source = {
            "table": "balance_recheck",
            "step": "balances",
            "title": "动平衡复检",
            "id": bal.get("id"),
            "no": bal.get("bal_no"),
            "batch_no": batch_no,
            "status": FAIL_STATUS,
            "reason": reason,
        }

    for f in fails:
        if f["table"] == "balance_recheck":
            continue
        reasons.append(f"{f['title']} {f['no']} 落失败档，连带禁签")
        if source is None:
            source = f

    locked = bal_failed or bool(fails)

    if locked:
        state, lamp = "FAIL_LOCK", "red"
    elif bal is None:
        state, lamp = "NO_BALANCE", "gray"
    elif str(bal.get("status") or "") in BALANCE_PASS_STATUSES:
        state, lamp = "READY", "green"
    else:
        state, lamp = "PENDING", "amber"

    return {
        "batch_no": batch_no,
        "locked": locked,
        "lamp": lamp,
        "state": state,
        # 可签读集合只收「动平衡清锁且通过」的批号；失败档永远 False
        "signable": (not locked) and state == "READY",
        "source": source,
        "source_no": (source or {}).get("no"),
        "reasons": reasons,
        "rule": RULE_TEXT,
        "balance": bal,
        "chain_failures": fails,
    }


def locks_bundle(ref: str = "") -> dict[str, Any]:
    """动平衡抽检栏 / 出厂签策略屏共用的锁束（按动平衡行枚举批号）。"""
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM balance_recheck ORDER BY id ASC").fetchall()
        latest: dict[str, dict[str, Any]] = {}
        for r in rows:
            d = _dict(r) or {}
            latest[str(d.get("batch_no"))] = d
        locks = [lock_for_batch(conn, batch) for batch in latest]
        if ref:
            ref = str(ref).strip()
            locks = [
                l for l in locks
                if l["batch_no"] == ref or (l.get("source_no") or "") == ref
            ]
        signable = [l["batch_no"] for l in locks if l.get("signable")]
        locked = [l["batch_no"] for l in locks if l.get("locked")]
        try:
            from services.rules import rule_balances_blockers, rule_certs_blockers
            procedure = {
                "balance_blockers": rule_balances_blockers(
                    latest.get(locks[0]["batch_no"]) if locks and locks[0].get("balance") else None
                ),
                "cert_blockers": rule_certs_blockers(),
            }
        except Exception:
            procedure = {"balance_blockers": [RULE_TEXT], "cert_blockers": [RULE_TEXT]}
    return {
        "product": PRODUCT,
        "version": "tc09-1",
        "ref": ref or "",
        "rule": RULE_TEXT,
        "locks": locks,
        "signable_batches": signable,
        "locked_batches": locked,
        "procedure": procedure,
    }


def merge_zone(ref: str = "") -> dict[str, Any]:
    """均匀合并区齐套灯：把主链七张批次表按 batch_no 合并，灯态只认同源锁。"""
    with _connect() as conn:
        batch_set: set[str] = set()
        step_data: dict[str, dict[str, dict[str, Any]]] = {}
        for table, no_col, _title in CHAIN_BATCH_TABLES:
            for r in conn.execute(f"SELECT * FROM {table} ORDER BY id ASC").fetchall():
                d = _dict(r) or {}
                batch = str(d.get("batch_no") or "").strip()
                if not batch:
                    continue
                batch_set.add(batch)
                step_data.setdefault(batch, {})[table] = {
                    "table": table,
                    "key": CHAIN_STEP_KEYS[table],
                    "title": CHAIN_TITLE_ZH[table],
                    "no": d.get(no_col) or d.get("batch_no"),
                    "status": d.get("status"),
                    "present": True,
                    "failed": str(d.get("status") or "") == FAIL_STATUS,
                    "note": d.get("note") or "",
                }

        ref = str(ref or "").strip()
        batches = sorted(batch_set)
        if ref:
            batches = [b for b in batches if b == ref]

        rows_out: list[dict[str, Any]] = []
        for batch in batches:
            steps_map = step_data.get(batch, {})
            steps = []
            present = 0
            failed_steps = []
            for table, _no, title in CHAIN_BATCH_TABLES:
                st = steps_map.get(table)
                if st:
                    present += 1
                    if st["failed"]:
                        failed_steps.append(title)
                    steps.append(st)
                else:
                    steps.append({
                        "table": table, "key": CHAIN_STEP_KEYS[table], "title": title,
                        "no": None, "status": None, "present": False, "failed": False, "note": "",
                    })
            lock = lock_for_batch(conn, batch)
            # 齐套灯：失败红锁优先（绝不把失败胎涂绿）；动平衡通过才绿；余者琥珀/灰
            lamp = lock["lamp"]
            rows_out.append({
                "batch_no": batch,
                "lamp": lamp,
                "locked": lock["locked"],
                "signable": lock["signable"],
                "state": lock["state"],
                "source_no": lock.get("source_no"),
                "reasons": lock["reasons"],
                "failed_steps": failed_steps,
                "steps": steps,
                "completeness": {"present": present, "total": len(CHAIN_BATCH_TABLES),
                                 "all_present": present == len(CHAIN_BATCH_TABLES)},
            })
        # 红锁排在最前，便于合并区首屏见红
        rows_out.sort(key=lambda x: (0 if x["lamp"] == "red" else 1, x["batch_no"]))
        red = [r["batch_no"] for r in rows_out if r["lamp"] == "red"]
        green = [r["batch_no"] for r in rows_out if r["lamp"] == "green"]
    return {"rows": rows_out, "red_batches": red, "green_batches": green,
            "rule": RULE_TEXT}


# ---------------------------------------------------------------------------
# 写口：甲案同事务签发 / 预挂 / 挂红
# ---------------------------------------------------------------------------

def _archive_rejection(*, batch_no: str, cert_no: str, payload: dict[str, Any],
                       outcome: str, reason: str, lock_source: str,
                       actor: str, session_id: str = "") -> int | None:
    """拒绝尝试沉只读归档（独立连接，确保回滚签发事务后归档仍在）。"""
    try:
        with _connect() as conn:
            cur = conn.execute(
                "INSERT INTO sign_archive(archive_no,batch_no,cert_no,payload,outcome,reason,"
                "lock_source,actor,session_id,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (f"ARC-{secrets.token_hex(4).upper()}", batch_no, cert_no or "",
                 json.dumps(payload or {}, ensure_ascii=False), outcome, reason,
                 lock_source or "", actor or "system", session_id or "", now_iso()),
            )
            conn.commit()
            return int(cur.lastrowid)
    except Exception:
        return None


def _cert_by_id(conn: sqlite3.Connection, cert_id: int) -> dict[str, Any] | None:
    return _dict(conn.execute("SELECT * FROM cure_cert WHERE id=?", (cert_id,)).fetchone())


def _edge_by_cert(conn: sqlite3.Connection, cert_id: int) -> dict[str, Any] | None:
    return _dict(conn.execute("SELECT * FROM cert_balance_edge WHERE cert_id=?", (cert_id,)).fetchone())


def _reject(conn: sqlite3.Connection, *, batch_no: str, payload: dict[str, Any],
            lock: dict[str, Any], outcome: str, code: str, status: int,
            actor: str, session_id: str = "") -> LockRejected:
    """回滚当前签发事务，落归档/审计，构造拒写异常。"""
    try:
        conn.rollback()
    except Exception:
        pass
    reason = "；".join(lock.get("reasons") or []) or RULE_TEXT
    cert_no = str((payload or {}).get("cert_no") or "")
    _archive_rejection(
        batch_no=batch_no, cert_no=cert_no, payload=payload, outcome=outcome,
        reason=reason, lock_source=str(lock.get("source_no") or ""),
        actor=actor, session_id=session_id,
    )
    try:
        audit("sign_archive", 0, outcome, f"{batch_no} 拒签留档: {reason}", actor)
    except Exception:
        pass
    return LockRejected(reason, code=code, status=status, lock=lock)


def sign_formal(payload: dict[str, Any], actor: str, session_id: str = "") -> dict[str, Any]:
    """甲案核心：失败档同事务拒写签发主行 + 动平衡挂靠边；成功则双写同提交。"""
    data = dict(payload or {})
    batch_no = str(data.get("batch_no") or "").strip()
    cert_no = str(data.get("cert_no") or "").strip()
    if not batch_no:
        raise ValueError("batch_no不能为空")
    if data.get("sign_grade") in (None, ""):
        grade = 9.6
    else:
        try:
            grade = float(data.get("sign_grade"))
        except (TypeError, ValueError):
            raise ValueError("sign_grade必须为数字")
    target_status = str(data.get("status") or "正式")
    if target_status not in SIGN_STATUSES:
        target_status = "正式"
    note = str(data.get("note") or "TC09 出厂硫化签（动平衡清锁后同事务双写）")
    actor = actor or "system"

    conn = _connect()
    cert_id = 0
    try:
        conn.execute("BEGIN IMMEDIATE")
        lock = lock_for_batch(conn, batch_no)
        if lock["locked"]:
            raise _reject(
                conn, batch_no=batch_no, payload=data, lock=lock,
                outcome="REJECTED_FAILED_LOCK", code="FAIL_LOCK", status=409,
                actor=actor, session_id=session_id,
            )

        existing_cert = conn.execute(
            "SELECT id,cert_no,status FROM cure_cert WHERE batch_no=? "
            "AND status IN ('正式','已签发') ORDER BY id LIMIT 1",
            (batch_no,),
        ).fetchone()
        existing_edge = conn.execute(
            "SELECT id,cert_id FROM cert_balance_edge WHERE batch_no=? ORDER BY id LIMIT 1",
            (batch_no,),
        ).fetchone()
        if existing_cert is not None or existing_edge is not None:
            lock["locked"] = True
            lock["lamp"] = "red"
            lock["state"] = "ALREADY_SIGNED"
            lock["signable"] = False
            who = ""
            if existing_cert is not None:
                who = f"已存在正式签 {existing_cert['cert_no']}"
            else:
                who = "已存在动平衡挂靠边"
            lock["reasons"] = [f"批号 {batch_no} {who}；同胎两侧抢签只一路"]
            raise _reject(
                conn, batch_no=batch_no, payload=data, lock=lock,
                outcome="REJECTED_RACE_DUPLICATE", code="ALREADY_SIGNED", status=409,
                actor=actor, session_id=session_id,
            )

        if not cert_no:
            cert_no = f"CERT-{batch_no}-{secrets.token_hex(3).upper()}"
        ts = now_iso()
        cur = conn.execute(
            "INSERT INTO cure_cert(cert_no,batch_no,sign_grade,status,note,actor,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (cert_no, batch_no, grade, target_status, note, actor, ts, ts),
        )
        cert_id = int(cur.lastrowid)
        bal = lock.get("balance") or {}
        edge_no = f"EDGE-{batch_no}-{cert_id}-{secrets.token_hex(2).upper()}"
        conn.execute(
            "INSERT INTO cert_balance_edge(edge_no,cert_id,cert_no,batch_no,balance_id,bal_no,"
            "balance_status,lock_state,link_status,actor,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (edge_no, cert_id, cert_no, batch_no, bal.get("id"), bal.get("bal_no"),
             bal.get("status"), lock["state"], "已签", actor, ts),
        )
        conn.commit()
    except LockRejected:
        raise
    except sqlite3.IntegrityError as e:
        try:
            conn.rollback()
        except Exception:
            pass
        # 唯一索引兜底：并发抢签落败方（ux_cert_formal_batch / ux_cert_edge_batch）
        bundle = locks_bundle()
        race_lock = next(
            (l for l in bundle.get("locks", []) if l["batch_no"] == batch_no), None
        ) or {
            "batch_no": batch_no, "locked": True, "lamp": "red",
            "state": "ALREADY_SIGNED", "signable": False, "source_no": None,
            "reasons": [f"批号 {batch_no} 并发抢签触发唯一约束，只一路成立"],
        }
        race_lock["locked"] = True
        race_lock["lamp"] = "red"
        race_lock["state"] = "ALREADY_SIGNED"
        race_lock["signable"] = False
        _archive_rejection(batch_no=batch_no, cert_no=cert_no, payload=data,
                           outcome="REJECTED_RACE_UNIQUE", reason="并发抢签唯一约束拦截",
                           lock_source=str(race_lock.get("source_no") or ""), actor=actor,
                           session_id=session_id)
        raise LockRejected(f"批号 {batch_no} 已有一路正式签发，抢签只一路（{e}）",
                           code="ALREADY_SIGNED", status=409, lock=race_lock)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()

    audit("cure_cert", cert_id, "sign",
          f"TC09 签发主行+动平衡挂靠边同事务写入 batch={batch_no} "
          f"bal={(lock.get('balance') or {}).get('bal_no')}", actor)
    with _connect() as ro:
        item = _cert_by_id(ro, cert_id)
        edge = _edge_by_cert(ro, cert_id)
    return {"item": item, "edge": edge, "lock": lock}


def sign_existing_cert(cert: dict[str, Any], target_status: str, actor: str) -> dict[str, Any]:
    """既有草稿签走状态口升正式时，同样过失败锁并补挂靠边（同事务）。"""
    cert = dict(cert or {})
    cert_id = int(cert["id"])
    batch_no = str(cert.get("batch_no") or "").strip()
    actor = actor or cert.get("actor") or "system"
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        lock = lock_for_batch(conn, batch_no)
        if lock["locked"]:
            raise _reject(
                conn, batch_no=batch_no, payload=cert, lock=lock,
                outcome="REJECTED_FAILED_LOCK", code="FAIL_LOCK", status=409,
                actor=actor,
            )
        edge = _edge_by_cert(conn, cert_id)
        if edge is None:
            dup = conn.execute(
                "SELECT id,cert_id FROM cert_balance_edge WHERE batch_no=? ORDER BY id LIMIT 1",
                (batch_no,),
            ).fetchone()
            if dup is not None:
                lock["locked"] = True
                lock["lamp"] = "red"
                lock["state"] = "ALREADY_SIGNED"
                lock["signable"] = False
                lock["reasons"] = [f"批号 {batch_no} 已有其他签发边，同胎抢签只一路"]
                raise _reject(conn, batch_no=batch_no, payload=cert, lock=lock,
                              outcome="REJECTED_RACE_DUPLICATE", code="ALREADY_SIGNED",
                              status=409, actor=actor)
        ts = now_iso()
        conn.execute("UPDATE cure_cert SET status=?, updated_at=? WHERE id=?",
                     (target_status, ts, cert_id))
        if edge is None:
            bal = lock.get("balance") or {}
            conn.execute(
                "INSERT INTO cert_balance_edge(edge_no,cert_id,cert_no,batch_no,balance_id,bal_no,"
                "balance_status,lock_state,link_status,actor,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (f"EDGE-{batch_no}-{cert_id}-{secrets.token_hex(2).upper()}", cert_id,
                 cert.get("cert_no"), batch_no, bal.get("id"), bal.get("bal_no"),
                 bal.get("status"), lock["state"], "已签", actor, ts),
            )
        conn.commit()
    except LockRejected:
        raise
    except sqlite3.IntegrityError as e:
        try:
            conn.rollback()
        except Exception:
            pass
        raise LockRejected(f"升正触发唯一约束，同胎只一路: {e}", code="ALREADY_SIGNED",
                           status=409, lock={"batch_no": batch_no, "locked": True})
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()
    audit("cure_cert", cert_id, "sign-status",
          f"TC09 状态口升正式并补挂靠边 batch={batch_no} -> {target_status}", actor)
    with _connect() as ro:
        item = _cert_by_id(ro, cert_id)
        edge = _edge_by_cert(ro, cert_id)
    return {"item": item, "edge": edge, "lock": lock}


def prehang_sign(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    """硫变席预挂签：与正式签发同一把失败锁；失败胎不准预挂。"""
    data = dict(payload or {})
    batch_no = str(data.get("batch_no") or "").strip()
    if not batch_no:
        raise ValueError("batch_no不能为空")
    rheo_no = str(data.get("rheo_no") or "").strip()
    note = str(data.get("note") or "硫变席预挂签")
    actor = actor or "system"

    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        lock = lock_for_batch(conn, batch_no)
        if lock["locked"]:
            raise _reject(
                conn, batch_no=batch_no, payload=data, lock=lock,
                outcome="PREHANG_BLOCKED_FAILED_LOCK", code="FAIL_LOCK", status=409,
                actor=actor,
            )
        existing = conn.execute(
            "SELECT * FROM sign_prehang WHERE batch_no=? AND status='预挂' ORDER BY id LIMIT 1",
            (batch_no,),
        ).fetchone()
        if existing is not None:
            conn.rollback()
            return {"item": _dict(existing), "idempotent": True, "lock": lock}
        ts = now_iso()
        cur = conn.execute(
            "INSERT INTO sign_prehang(prehang_no,batch_no,rheo_no,status,note,actor,created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (f"PH-{batch_no}-{secrets.token_hex(3).upper()}", batch_no, rheo_no or None,
             "预挂", note, actor, ts),
        )
        pid = int(cur.lastrowid)
        conn.commit()
    except LockRejected:
        raise
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()
    audit("sign_prehang", pid, "prehang", f"硫变席预挂签 batch={batch_no} rheo={rheo_no}", actor)
    with _connect() as ro:
        item = _dict(ro.execute("SELECT * FROM sign_prehang WHERE id=?", (pid,)).fetchone())
    return {"item": item, "idempotent": False, "lock": lock}


def pin_balance_failed(bal_id: int, reason: str, actor: str) -> dict[str, Any]:
    """动平衡复检席：判失败挂红，并把原因钉进 fail_reason/note 详情。"""
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("失败原因不能为空")
    ts = now_iso()
    with _connect() as conn:
        old = _dict(conn.execute("SELECT * FROM balance_recheck WHERE id=?", (bal_id,)).fetchone())
        if old is None:
            raise ValueError("动平衡记录不存在")
        conn.execute(
            "UPDATE balance_recheck SET status=?, fail_reason=?, note=?, updated_at=? WHERE id=?",
            (FAIL_STATUS, reason, f"[失败原因] {reason}", ts, bal_id),
        )
        conn.commit()
        item = _dict(conn.execute("SELECT * FROM balance_recheck WHERE id=?", (bal_id,)).fetchone())
    audit("balance_recheck", bal_id, "fail", f"动平衡判失败挂红: {reason}", actor)
    return item or {}


def list_archive(limit: int = 200) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM sign_archive ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def list_prehangs(limit: int = 200) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM sign_prehang ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def reconcile() -> dict[str, Any]:
    """失败态主表 ⋈ 签章边 跨表联查双写对账，输出账实同源结论与分裂清单。"""
    splits: list[dict[str, Any]] = []
    with _connect() as conn:
        certs = [dict(r) for r in conn.execute(
            "SELECT * FROM cure_cert WHERE status IN ('正式','已签发') ORDER BY id"
        ).fetchall()]
        edges = [dict(r) for r in conn.execute("SELECT * FROM cert_balance_edge ORDER BY id")]
        balances = [dict(r) for r in conn.execute("SELECT * FROM balance_recheck ORDER BY id")]
        archives = [dict(r) for r in conn.execute("SELECT * FROM sign_archive ORDER BY id")]
        prehangs = [dict(r) for r in conn.execute("SELECT * FROM sign_prehang ORDER BY id")]

        latest_bal: dict[str, dict[str, Any]] = {}
        for b in balances:
            latest_bal[str(b.get("batch_no"))] = b

        edge_by_cert = {e["cert_id"]: e for e in edges}
        edge_by_batch = {e["batch_no"]: e for e in edges}
        cert_ids = {c["id"] for c in certs}
        edge_cert_ids = {e["cert_id"] for e in edges}

        join_rows = []
        for c in certs:
            batch = str(c.get("batch_no") or "")
            edge = edge_by_cert.get(c["id"])
            bal = latest_bal.get(batch)
            bal_status = str((bal or {}).get("status") or "")
            row = {
                "cert_id": c["id"], "cert_no": c.get("cert_no"), "batch_no": batch,
                "cert_status": c.get("status"),
                "edge_id": (edge or {}).get("id"), "edge_no": (edge or {}).get("edge_no"),
                "balance_id": (bal or {}).get("id"), "bal_no": (bal or {}).get("bal_no"),
                "balance_status": bal_status or None,
                "same_source": bool(edge and edge.get("balance_id") == (bal or {}).get("id")),
            }
            join_rows.append(row)
            if bal_status == FAIL_STATUS:
                splits.append({
                    "type": "FAILED_BALANCE_WITH_FORMAL_CERT",
                    "batch_no": batch, "cert_no": c.get("cert_no"),
                    "bal_no": (bal or {}).get("bal_no"),
                    "detail": "正式签主行已立而动平衡仍失败档（账实分裂）",
                })
            if edge is None:
                splits.append({
                    "type": "FORMAL_CERT_MISSING_EDGE",
                    "batch_no": batch, "cert_no": c.get("cert_no"),
                    "detail": "正式签主行缺动平衡挂靠边",
                })
            elif not row["same_source"]:
                splits.append({
                    "type": "EDGE_BALANCE_MISMATCH",
                    "batch_no": batch, "cert_no": c.get("cert_no"),
                    "detail": "挂靠边指向的动平衡行与当前主表不一致",
                })

        for e in edges:
            if e["cert_id"] not in cert_ids:
                # 边挂在草稿/不存在的主行上（新流程边只随正式主行同事务写入）
                cert_any = conn.execute("SELECT id,status FROM cure_cert WHERE id=?",
                                        (e["cert_id"],)).fetchone()
                if cert_any is None or str(cert_any["status"]) in SIGN_STATUSES:
                    splits.append({
                        "type": "ORPHAN_EDGE",
                        "batch_no": e.get("batch_no"), "edge_no": e.get("edge_no"),
                        "detail": "签章边无对应正式签主行",
                    })
            bal = latest_bal.get(str(e.get("batch_no") or ""))
            if bal and str(bal.get("status") or "") == FAIL_STATUS:
                splits.append({
                    "type": "EDGE_ON_FAILED_BALANCE",
                    "batch_no": e.get("batch_no"), "edge_no": e.get("edge_no"),
                    "bal_no": bal.get("bal_no"),
                    "detail": "挂靠边挂在失败动平衡档上",
                })

        counts = {
            "formal_certs": len(certs),
            "edges": len(edges),
            "balances": len(balances),
            "balance_failed": sum(1 for b in balances if str(b.get("status")) == FAIL_STATUS),
            "archive": len(archives),
            "prehangs": len(prehangs),
        }

    # 去重（同一分裂可能从主行/边两侧各报一次）
    uniq: list[dict[str, Any]] = []
    seen = set()
    for s in splits:
        key = (s["type"], s.get("batch_no"), s.get("cert_no") or s.get("edge_no"))
        if key not in seen:
            seen.add(key)
            uniq.append(s)
    return {
        "consistent": not uniq,
        "counts": counts,
        "join": join_rows,
        "splits": uniq,
        "source_of_truth": "balance_recheck.status + cure_cert(status∈正式/已签发) ⋈ cert_balance_edge",
    }
