# -*- coding: utf-8 -*-
from __future__ import annotations
from db import connect, ensure_db, now_iso
from auth import ensure_users


def seed_data() -> None:
    ensure_users()
    ensure_db()
    with connect() as conn:
        # 任取第一业务表判断是否已有种子
        first = 'green_tire'
        n = conn.execute(f"SELECT COUNT(*) AS c FROM {first}").fetchone()["c"]
        if n:
            return
        conn.execute("INSERT INTO green_tire(mold_lot, sku, blank_kg, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['MOLD-01', 'SKU-01', 11.0, '草稿', 'seed-greens', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO cure_batch(batch_no, mold_lot, charge_pcs, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['BATC-02', 'MOLD-02', 12.0, '试硫', 'seed-batches', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO press_curve(curve_no, batch_no, peak_c, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['CURV-03', 'BATC-03', 13.0, '待开', 'seed-curves', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO rheometer_point(rheo_no, batch_no, tc90_s, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['RHEO-04', 'BATC-04', 14.0, '未记', 'seed-rheos', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO demold_cool(cool_no, batch_no, exit_c, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['COOL-05', 'BATC-05', 15.0, '降温中', 'seed-cools', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO uniformity_check(uni_no, batch_no, rfv, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['UNI_-06', 'BATC-06', 16.0, '待测', 'seed-unifys', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO balance_recheck(bal_no, batch_no, gram_mm, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['BAL_-07', 'BATC-07', 17.0, '未测', 'seed-balances', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO cure_cert(cert_no, batch_no, sign_grade, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['CERT-08', 'BATC-08', 18.0, '草稿', 'seed-certs', 'seeder', now_iso(), now_iso()])
        conn.commit()
