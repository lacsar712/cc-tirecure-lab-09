# -*- coding: utf-8 -*-
"""TC09 验收夹具（test_tc09_jia / yi / race 共用）。

做法：把 db 模块的库路径指到 pytest 临时目录，再在进程内直驱
``http_core.handle``（与 Quart 路由同一分发口），从而用真实登录态、
真实 SQL 写口与真实 sqlite 事务复现「动平衡失败档偷签发」。

注意：本文件只提供夹具与测试通路，不含任何业务修复；红灯阶段它面对的是
未加固的基线代码。
"""
from __future__ import annotations

import json
import sqlite3
import sys
import threading
import time
from pathlib import Path

import pytest

WORKSPACE = Path(__file__).resolve().parents[1]
BACKEND_DIR = WORKSPACE / "backend"
FRONTEND_DIR = WORKSPACE / "frontend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# 注意：不在模块顶层 import db —— 存量 tests/test_main_chain.py、test_seed.py
# 依赖「先 monkeypatch.setenv(TIRECURE_DATA) 再 import db」；顶层导入会把
# db.DATA 静态绑到 /data，导致存量用例在无 /data 写权限的环境里 PermissionError。
# TC09 夹具自身在 fixture 内显式 import db 并 monkeypatch db.DATA/DB_PATH。


class Resp:
    """http_core.handle 返回的六元组的轻量包装。"""

    def __init__(self, status: int, raw: bytes, ct: str):
        self.status = status
        self.raw = raw if isinstance(raw, (bytes, bytearray)) else str(raw).encode("utf-8")
        self.ct = ct or ""
        try:
            self.json = json.loads(self.raw.decode("utf-8"))
        except Exception:
            self.json = None

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    def text(self) -> str:
        return self.raw.decode("utf-8", errors="replace")


class Harness:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)

    @staticmethod
    def _now_iso() -> str:
        from db import now_iso
        return now_iso()

    # ---- HTTP 直驱 -------------------------------------------------------
    def call(self, method: str, path: str, body=None, token: str | None = None,
             cookies: dict | None = None, headers: dict | None = None) -> Resp:
        hdrs = dict(headers or {})
        if token:
            hdrs.setdefault("X-Tirecure-Token", token)
        from http_core import handle
        st, b, ct, _set_c, _del_c, _redir = handle(
            method, path, body if body is not None else {}, dict(cookies or {}), hdrs
        )
        return Resp(st, b, ct)

    def login(self, username: str = "dispatcher", password: str = "tirecure") -> str:
        r = self.call("POST", "/api/login", {"username": username, "password": password})
        assert r.status == 200, f"登录失败: {r.text()}"
        return r.json["token"]

    # ---- 直连 sqlite 对账 -------------------------------------------------
    def sql(self, sql: str, args=(), commit: bool = False) -> list[dict]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.execute(sql, tuple(args))
            rows = [dict(r) for r in cur.fetchall()]
            if commit:
                conn.commit()
            return rows
        finally:
            conn.close()

    def exec_sql(self, sql: str, args=()) -> None:
        self.sql(sql, args, commit=True)

    def table_exists(self, name: str) -> bool:
        return bool(self.sql(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ))

    def columns(self, table: str) -> list[str]:
        return [r["name"] for r in self.sql(f"PRAGMA table_info({table})")]

    # ---- TC09 夹具：先挂红 -----------------------------------------------
    def mark_balance_failed(self, bal_no: str = "BAL_-07",
                             reason: str = "残留不平衡量 18.6 g·mm 超过限值 12.0 g·mm（TC09 夹具挂红）") -> dict:
        """把动平衡行钉进失败档并把原因钉在详情字段（兼容有无 fail_reason 列）。"""
        ts = self._now_iso()
        note = f"[失败原因] {reason}"
        if "fail_reason" in self.columns("balance_recheck"):
            self.exec_sql(
                "UPDATE balance_recheck SET status=?, note=?, fail_reason=?, updated_at=? WHERE bal_no=?",
                ("失败", note, reason, ts, bal_no),
            )
        else:
            self.exec_sql(
                "UPDATE balance_recheck SET status=?, note=?, updated_at=? WHERE bal_no=?",
                ("失败", note, ts, bal_no),
            )
        row = self.balance(bal_no)
        assert row is not None, f"夹具缺动平衡行 {bal_no}"
        return row

    def add_good_balance(self, batch_no: str = "BATC-YI-OK", bal_no: str = "BAL-YI-OK",
                         status: str = "已完成", gram_mm: float = 3.6) -> dict:
        self.exec_sql(
            "INSERT INTO balance_recheck(bal_no,batch_no,gram_mm,status,note,actor,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (bal_no, batch_no, gram_mm, status, "tc09 good fixture", "fixture",
             self._now_iso(), self._now_iso()),
        )
        return self.balance(bal_no)

    def balance(self, bal_no: str = "BAL_-07") -> dict | None:
        rows = self.sql("SELECT * FROM balance_recheck WHERE bal_no=?", (bal_no,))
        return rows[0] if rows else None

    def balances(self) -> list[dict]:
        return self.sql("SELECT * FROM balance_recheck ORDER BY id")

    def formal_certs(self, batch_no: str) -> list[dict]:
        return self.sql(
            "SELECT * FROM cure_cert WHERE batch_no=? AND status IN ('正式','已签发') ORDER BY id",
            (batch_no,),
        )

    def all_certs(self, batch_no: str | None = None) -> list[dict]:
        if batch_no:
            return self.sql("SELECT * FROM cure_cert WHERE batch_no=? ORDER BY id", (batch_no,))
        return self.sql("SELECT * FROM cure_cert ORDER BY id")

    def edges(self, batch_no: str) -> list[dict]:
        if not self.table_exists("cert_balance_edge"):
            return []
        return self.sql("SELECT * FROM cert_balance_edge WHERE batch_no=? ORDER BY id", (batch_no,))

    def archive_rows(self, batch_no: str | None = None) -> list[dict]:
        if not self.table_exists("sign_archive"):
            return []
        if batch_no:
            return self.sql("SELECT * FROM sign_archive WHERE batch_no=? ORDER BY id", (batch_no,))
        return self.sql("SELECT * FROM sign_archive ORDER BY id")

    def prehangs(self, batch_no: str) -> list[dict]:
        if not self.table_exists("sign_prehang"):
            return []
        return self.sql("SELECT * FROM sign_prehang WHERE batch_no=? ORDER BY id", (batch_no,))

    # ---- 并发 -------------------------------------------------------------
    def concurrent(self, jobs: list, timeout: float = 30.0) -> tuple[list, float]:
        """jobs: list[callable(idx)->Resp]；栅栏对齐后真并发，返回 (结果, 耗时秒)。"""
        import concurrent.futures as cf

        barrier = threading.Barrier(len(jobs))

        def run(i: int, fn):
            barrier.wait(timeout=10)
            return fn(i)

        t0 = time.perf_counter()
        with cf.ThreadPoolExecutor(max_workers=max(2, len(jobs))) as ex:
            futs = [ex.submit(run, i, fn) for i, fn in enumerate(jobs)]
            out = [f.result(timeout=timeout) for f in futs]
        return out, time.perf_counter() - t0


@pytest.fixture
def tc09(tmp_path, monkeypatch) -> Harness:
    """每个测试一个全新临时库：建用户/表/种子（含 BAL_-07=未测）。"""
    monkeypatch.setenv("TIRECURE_DATA", str(tmp_path))
    monkeypatch.setenv("LAB_FRONTEND", str(FRONTEND_DIR))

    import db
    db_path = tmp_path / "tirecure.sqlite3"
    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", db_path)

    import auth
    import seed

    db.ensure_db()
    auth.ensure_users()
    seed.seed_data()
    return Harness(db_path)
