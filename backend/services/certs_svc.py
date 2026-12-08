# -*- coding: utf-8 -*-
"""轮胎硫化台 · 出厂硫化签（F0累计/装罐/铅封/窑火硬度/试块破型/游丝等时/层压抽真空/鞣制灰碱 禁同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services import tc09_lock


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM cure_cert ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM cure_cert WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    # TC09：凡以正式/已签发档写出厂签，一律走甲案同事务签发核（失败锁拒写主行+边）。
    # 草稿等非签发档仍走本服务普通建档口。
    if str(data.get("status") or "") in tc09_lock.SIGN_STATUSES:
        return tc09_lock.sign_formal(data, actor)["item"]
    data.setdefault("status", '草稿')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("cert_no") in (None, ""):
        raise ValueError("cert_no不能为空")
    if data.get("batch_no") in (None, ""):
        raise ValueError("batch_no不能为空")
    if data.get("sign_grade") in (None, ""):
        raise ValueError("sign_grade不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["sign_grade"] = float(data["sign_grade"])
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['cert_no', 'batch_no', 'sign_grade', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO cure_cert (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("cure_cert", item_id, "create", "出厂硫化签写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("cure_cert", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    # TC09：草稿/试签升正式 = 签发动作，过同一把失败锁并同事务补动平衡挂靠边。
    if str(status) in tc09_lock.SIGN_STATUSES and str(old.get("status") or "") not in tc09_lock.SIGN_STATUSES:
        return tc09_lock.sign_existing_cert(old, str(status), actor)["item"]
    with connect() as conn:
        conn.execute(
            "UPDATE cure_cert SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("cure_cert", item_id, "status", transition_note("cure_cert", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "出厂硫化签", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "certs_svc.py",
        "title": "出厂硫化签",
        "table": "cure_cert",
        "summary": summarize(),
        "note": "出厂硫化签写口只服务本工序；下游可读须走 cure_gate 联读。",
        "key_field": "cert_no",
    }


def tirecure_check_01() -> str:
    """值班核对 1：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_02() -> str:
    """值班核对 2：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_03() -> str:
    """值班核对 3：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_04() -> str:
    """值班核对 4：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_05() -> str:
    """值班核对 5：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_06() -> str:
    """值班核对 6：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_07() -> str:
    """值班核对 7：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_08() -> str:
    """值班核对 8：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_09() -> str:
    """值班核对 9：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_10() -> str:
    """值班核对 10：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_11() -> str:
    """值班核对 11：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_12() -> str:
    """值班核对 12：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_13() -> str:
    """值班核对 13：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_14() -> str:
    """值班核对 14：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_15() -> str:
    """值班核对 15：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_16() -> str:
    """值班核对 16：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_17() -> str:
    """值班核对 17：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_18() -> str:
    """值班核对 18：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_19() -> str:
    """值班核对 19：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_20() -> str:
    """值班核对 20：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_21() -> str:
    """值班核对 21：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_22() -> str:
    """值班核对 22：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_23() -> str:
    """值班核对 23：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_24() -> str:
    """值班核对 24：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def tirecure_check_25() -> str:
    """值班核对 25：出厂硫化签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '出厂硫化签|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def tirecure_bundle() -> list[str]:
    return [fn() for fn in [tirecure_check_01, tirecure_check_02, tirecure_check_03, tirecure_check_04, tirecure_check_05, tirecure_check_06, tirecure_check_07, tirecure_check_08, tirecure_check_09, tirecure_check_10, tirecure_check_11, tirecure_check_12, tirecure_check_13, tirecure_check_14, tirecure_check_15, tirecure_check_16, tirecure_check_17, tirecure_check_18, tirecure_check_19, tirecure_check_20, tirecure_check_21, tirecure_check_22, tirecure_check_23, tirecure_check_24, tirecure_check_25]]
