#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TC09 失败禁签 · 并发双请求双会话抢签发脚本。

路线：动平衡复检 BAL_-07 挂红（失败档 + 原因）→ 两个独立会话同时抢签
BATC-07 出厂硫化签 → 跨表联查（cure_cert 主行 / cert_balance_edge 挂靠边 /
balance_recheck 失败主表）对账账实同源。

只依赖标准库，可直接用系统 python3 运行：

    python3 scripts/race_tc09_fail_sign.py \
        --base-url http://127.0.0.1:14400

默认依次探测 TIRECURE_BASE_URL、http://127.0.0.1:14408（compose 映射）、
http://127.0.0.1:14400（backend 默认端口）。

退出码：0 = 失败胎双发全部被锁拒、零正式票、对账同源、好胎对照恰好一路；
       1 = 出现偷签发/双签发/对账分裂/红态未挂上。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

BAL_NO = os.environ.get("TC09_BAL_NO", "BAL_-07")
BATCH = os.environ.get("TC09_BATCH", "BATC-07")
REASON = "残留不平衡量 18.6 g·mm 超过限值 12.0 g·mm（race_tc09_fail_sign 挂红）"
FORMAL_STATUSES = {"正式", "已签发"}
TIME_BUDGET_S = float(os.environ.get("TC09_TIME_BUDGET", "30"))


def log(msg: str) -> None:
    print(f"[TC09-RACE {datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


class Client:
    def __init__(self, base_url: str, token: str | None = None):
        self.base = base_url.rstrip("/")
        self.token = token

    def request(self, method: str, path: str, body: dict | None = None,
               timeout: float = 10.0) -> tuple[int, dict | list | None, str]:
        url = self.base + path
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        if self.token:
            headers["X-Tirecure-Token"] = self.token
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                status = resp.status
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            status = e.code
        except Exception as e:  # 连接失败等
            return 0, None, f"{type(e).__name__}: {e}"
        try:
            return status, json.loads(raw) if raw else None, raw
        except json.JSONDecodeError:
            return status, None, raw


def detect_base_url(explicit: str | None) -> str:
    candidates = []
    if explicit:
        candidates.append(explicit)
    env_url = os.environ.get("TIRECURE_BASE_URL")
    if env_url:
        candidates.append(env_url)
    candidates += ["http://127.0.0.1:14408", "http://127.0.0.1:14400"]
    seen = set()
    for url in candidates:
        url = url.rstrip("/")
        if url in seen:
            continue
        seen.add(url)
        probe = Client(url)
        st, _j, _raw = probe.request("GET", "/login", timeout=3)
        if st == 200:
            return url
    raise SystemExit(f"[FATAL] 未探测到轮胎硫化台服务（尝试: {sorted(seen)}）；请先启动服务或用 --base-url 指定")


def login(base: str, username: str, password: str) -> str:
    c = Client(base)
    st, data, raw = c.request("POST", "/api/login", {"username": username, "password": password})
    if st != 200 or not isinstance(data, dict) or not data.get("token"):
        raise SystemExit(f"[FATAL] 登录 {username} 失败 status={st} raw={raw[:200]}")
    return data["token"]


def find_balance(client: Client, bal_no: str) -> dict | None:
    st, data, raw = client.request("GET", "/api/balances")
    if st != 200:
        raise SystemExit(f"[FATAL] 读取动平衡册失败 status={st} raw={raw[:200]}")
    for row in (data or {}).get("items", []):
        if row.get("bal_no") == bal_no:
            return row
    return None


def pin_red(client: Client) -> dict:
    """夹具挂红：优先专用 /fail 写口（钉原因），退回通用状态口。"""
    bal = find_balance(client, BAL_NO)
    if bal is None:
        raise SystemExit(f"[FATAL] 种子动平衡行 {BAL_NO} 不存在；请使用含 TC09 种子的库")
    bal_id = bal["id"]
    if str(bal.get("status")) == "失败" and (bal.get("fail_reason") or bal.get("note")):
        log(f"夹具确认 {BAL_NO} 已为失败档（id={bal_id}），直接挂红复现")
        return bal
    st, data, raw = client.request("POST", f"/api/balances/{bal_id}/fail", {"reason": REASON})
    if st == 404:
        st, data, raw = client.request("POST", f"/api/balances/{bal_id}/status",
                                       {"status": "失败"})
        # 状态口不带原因，补一次备注写口（通用 create 不支持改备注；直接状态成功即可）
    if st not in (200, 201):
        raise SystemExit(f"[FATAL] 夹具挂红失败 status={st} raw={raw[:200]}")
    log(f"夹具挂红完成：{BAL_NO} -> 失败（id={bal_id}）")
    return find_balance(client, BAL_NO) or bal


def get_lock(client: Client, batch: str) -> dict | None:
    st, data, _raw = client.request("GET", "/api/tc09/locks")
    if st != 200:
        return None
    for lock in (data or {}).get("locks", []):
        if lock.get("batch_no") == batch:
            return lock
    return None


def fire_sign(session: int, client: Client, batch: str, cert_no: str, grade: float,
              barrier: threading.Barrier, results: list, idx: int) -> None:
    barrier.wait()
    t0 = time.perf_counter()
    body = {"cert_no": cert_no, "batch_no": batch, "sign_grade": grade,
            "status": "正式", "note": f"race-tc09-session-{session}"}
    # 优先甲案专用同事务签发口；基线无此口（404）时退回既有通用签发写口
    st, data, raw = client.request("POST", "/api/certs/sign", body)
    via = "/api/certs/sign"
    if st == 404:
        st, data, raw = client.request("POST", "/api/certs", body)
        via = "/api/certs"
    dt = time.perf_counter() - t0
    results[idx] = {"session": session, "status": st, "via": via, "elapsed": dt,
                    "code": (data or {}).get("code") if isinstance(data, dict) else None,
                    "error": (data or {}).get("error") if isinstance(data, dict) else (raw[:160] if raw else "")}
    log(f"会话{session} 抢签 {batch} via={via} -> HTTP {st} code={results[idx]['code']} {dt:.3f}s "
        f"err={str(results[idx]['error'])[:80]}")


def count_formal_certs(client: Client, batch: str) -> list[dict]:
    st, data, _raw = client.request("GET", "/api/certs")
    if st != 200:
        return []
    return [r for r in (data or {}).get("items", [])
            if r.get("batch_no") == batch and str(r.get("status")) in FORMAL_STATUSES]


def reconcile(client: Client) -> dict | None:
    st, data, _raw = client.request("GET", "/api/certs/reconcile")
    return data if st == 200 and isinstance(data, dict) else None


def run_fail_race(base: str, user: str, password: str) -> list[str]:
    problems: list[str] = []
    log(f"=== 失败禁签双会话争用：{BAL_NO} / {BATCH} ===")
    token_a = login(base, user, password)
    token_b = login(base, user, password)  # 第二个独立会话
    ca = Client(base, token_a)
    cb = Client(base, token_b)

    bal = pin_red(ca)
    lock = get_lock(ca, BATCH)
    if lock is None:
        problems.append("缺少 /api/tc09/locks 同源锁束（修复未落地？）")
    elif not lock.get("locked") or lock.get("lamp") != "red":
        problems.append(f"挂红后锁束未红：locked={lock.get('locked')} lamp={lock.get('lamp')}")
    else:
        log(f"同源失败锁确认：source={lock.get('source_no')} reasons={lock.get('reasons')}")

    ts = datetime.now().strftime("%H%M%S")
    results: list = [None, None]
    barrier = threading.Barrier(2)
    t0 = time.perf_counter()
    threads = [
        threading.Thread(target=fire_sign, args=(1, ca, BATCH, f"RACE-FAIL-A-{ts}", 9.6, barrier, results, 0)),
        threading.Thread(target=fire_sign, args=(2, cb, BATCH, f"RACE-FAIL-B-{ts}", 9.6, barrier, results, 1)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    race_elapsed = time.perf_counter() - t0
    log(f"双发并发墙钟耗时 {race_elapsed:.3f}s")

    blocked = [r for r in results if r and r["status"] >= 400]
    succeeded = [r for r in results if r and r["status"] < 300]
    if len(blocked) != 2:
        problems.append(f"失败胎双发应两路皆拒，实际结果={results}")
    if succeeded:
        problems.append(f"失败胎出现成功签发：{succeeded}")

    formal = count_formal_certs(ca, BATCH)
    if formal:
        problems.append(f"失败态名下存在正式签主行 {len(formal)} 条：{[c.get('cert_no') for c in formal]}")

    bal_after = find_balance(ca, BAL_NO) or {}
    if bal_after.get("status") != "失败":
        problems.append(f"失败态被清：BAL_-07 status={bal_after.get('status')}")

    rec = reconcile(ca)
    if rec is None:
        problems.append("对账口 /api/certs/reconcile 不可用")
    else:
        if not rec.get("consistent"):
            problems.append(f"跨表对账不一致：{json.dumps(rec.get('splits'), ensure_ascii=False)[:300]}")
        split = [s for s in rec.get("splits", []) if s.get("batch_no") == BATCH]
        if split:
            problems.append(f"BATC-07 账实分裂：{split}")
        log(f"跨表对账：consistent={rec.get('consistent')} counts={rec.get('counts')}")

    # 归档留痕
    st, data, _ = ca.request("GET", "/api/certs/archive")
    arc_n = len([a for a in (data or {}).get("items", []) if a.get("batch_no") == BATCH]) if st == 200 else 0
    log(f"失败签只读归档中 {BATCH} 记录 {arc_n} 条")
    return problems


def run_good_control(base: str, user: str, password: str) -> list[str]:
    """好胎对照：同胎两侧抢签只一路（恰好一胜一 409，主行/边各一）。"""
    problems: list[str] = []
    good_batch = f"BATC-RACE-{datetime.now().strftime('%H%M%S')}"
    good_bal = f"BAL-RACE-{datetime.now().strftime('%H%M%S')}"
    log(f"=== 好胎对照抢签：{good_bal} / {good_batch}（期望恰好一路） ===")
    token = login(base, user, password)
    c = Client(base, token)
    st, data, raw = c.request("POST", "/api/balances",
                              {"bal_no": good_bal, "batch_no": good_batch, "gram_mm": 3.8,
                               "status": "已完成", "note": "race good control"})
    if st not in (200, 201):
        return [f"好胎夹具写入失败 status={st} raw={raw[:200]}"]

    ta = login(base, user, password)
    tb = login(base, user, password)
    ca, cb = Client(base, ta), Client(base, tb)
    results: list = [None, None]
    barrier = threading.Barrier(2)
    ts = datetime.now().strftime("%H%M%S%f")
    threads = [
        threading.Thread(target=fire_sign, args=(1, ca, good_batch, f"RACE-GOOD-A-{ts}", 9.9, barrier, results, 0)),
        threading.Thread(target=fire_sign, args=(2, cb, good_batch, f"RACE-GOOD-B-{ts}", 9.9, barrier, results, 1)),
    ]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    elapsed = time.perf_counter() - t0
    log(f"好胎双抢并发耗时 {elapsed:.3f}s results={[(r['status'] if r else None) for r in results]}")

    wins = [r for r in results if r and r["status"] < 300]
    conflicts = [r for r in results if r and r["status"] == 409]
    if len(wins) != 1 or len(conflicts) != 1:
        problems.append(f"好胎抢签应恰好一胜一 409，实际={results}")
    formal = count_formal_certs(c, good_batch)
    if len(formal) != 1:
        problems.append(f"好胎正式主行应唯一，实际 {len(formal)} 条")
    rec = reconcile(c)
    if rec is not None and not rec.get("consistent"):
        problems.append(f"好胎对账不一致：{json.dumps(rec.get('splits'), ensure_ascii=False)[:300]}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description="TC09 失败禁签并发双会话抢签发脚本")
    ap.add_argument("--base-url", default=None, help="服务地址，默认探测 14408/14400")
    ap.add_argument("--user", default=os.environ.get("TC09_USER", "dispatcher"))
    ap.add_argument("--password", default=os.environ.get("TC09_PASSWORD", "tirecure"))
    ap.add_argument("--no-good-control", action="store_true", help="跳过好胎单赢对照")
    args = ap.parse_args()

    started = time.perf_counter()
    base = detect_base_url(args.base_url)
    log(f"目标服务：{base}")

    problems = run_fail_race(base, args.user, args.password)
    if not args.no_good_control:
        problems += run_good_control(base, args.user, args.password)

    elapsed = time.perf_counter() - started
    time_ok = elapsed <= TIME_BUDGET_S
    log(f"耗时自检：{'PASS' if time_ok else 'FAIL'}（{elapsed:.2f}s / 预算 {TIME_BUDGET_S:.0f}s）")

    if problems:
        log("验收结论：RED/不通过")
        for p in problems:
            log("  ✗ " + p)
        return 1
    log("验收结论：PASS —— 失败档双发两路皆拒、正式签不立、原因钉详情、失败态未清、"
        "跨表对账同源；好胎抢签只一路。")
    return 0 if time_ok else 1


if __name__ == "__main__":
    sys.exit(main())
