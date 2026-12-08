# -*- coding: utf-8 -*-
from __future__ import annotations
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(os.environ.get("TIRECURE_DATA") or "/data")
DB_PATH = DATA / "tirecure.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS green_tire(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  mold_lot TEXT NOT NULL,
  sku TEXT NOT NULL,
  blank_kg REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS cure_batch(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_no TEXT NOT NULL,
  mold_lot TEXT NOT NULL,
  charge_pcs REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS press_curve(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  curve_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  peak_c REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS rheometer_point(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  rheo_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  tc90_s REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS demold_cool(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cool_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  exit_c REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS uniformity_check(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  uni_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  rfv REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS balance_recheck(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  bal_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  gram_mm REAL NOT NULL,
  status TEXT NOT NULL,
  fail_reason TEXT,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS cure_cert(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cert_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  sign_grade REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
-- TC09 签章挂靠边：出厂硫化签主行 ⋈ 动平衡复检行 的同事务边账
CREATE TABLE IF NOT EXISTS cert_balance_edge(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  edge_no TEXT NOT NULL,
  cert_id INTEGER NOT NULL,
  cert_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  balance_id INTEGER,
  bal_no TEXT,
  balance_status TEXT,
  lock_state TEXT,
  link_status TEXT NOT NULL DEFAULT '已签',
  actor TEXT,
  created_at TEXT
);
-- TC09 失败签只读归档（凭证堆栈）：被失败锁/争用拒写的签发尝试沉此档，正式签章零改
CREATE TABLE IF NOT EXISTS sign_archive(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  archive_no TEXT UNIQUE,
  batch_no TEXT NOT NULL,
  cert_no TEXT,
  payload TEXT,
  outcome TEXT NOT NULL,
  reason TEXT,
  lock_source TEXT,
  actor TEXT,
  session_id TEXT,
  created_at TEXT
);
-- TC09 硫变席预挂签
CREATE TABLE IF NOT EXISTS sign_prehang(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  prehang_no TEXT UNIQUE,
  batch_no TEXT NOT NULL,
  rheo_no TEXT,
  status TEXT NOT NULL DEFAULT '预挂',
  note TEXT,
  actor TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL,
  role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  table_name TEXT, row_id INTEGER, action TEXT, detail TEXT, actor TEXT, created_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_cert_edge_batch ON cert_balance_edge(batch_no);
CREATE UNIQUE INDEX IF NOT EXISTS ux_cert_formal_batch ON cure_cert(batch_no)
  WHERE status IN ('正式', '已签发');
CREATE UNIQUE INDEX IF NOT EXISTS ux_prehang_active_batch ON sign_prehang(batch_no)
  WHERE status = '预挂';
CREATE INDEX IF NOT EXISTS ix_sign_archive_batch ON sign_archive(batch_no);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=20.0)
    conn.row_factory = sqlite3.Row
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """旧库增量列迁移（新库 SCHEMA 已含列，此处幂等）。"""
    bal_cols = [r["name"] for r in conn.execute("PRAGMA table_info(balance_recheck)").fetchall()]
    if "fail_reason" not in bal_cols:
        conn.execute("ALTER TABLE balance_recheck ADD COLUMN fail_reason TEXT")


def ensure_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.commit()


def audit(table: str, row_id: int, action: str, detail: str, actor: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
            (table, row_id, action, detail, actor, now_iso()),
        )
        conn.commit()
