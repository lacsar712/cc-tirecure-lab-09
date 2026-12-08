# -*- coding: utf-8 -*-
"""轮胎硫化台 · 行业规则册（功能题切口预留）。"""
from __future__ import annotations
from typing import Any

CHAIN = '生胎入模 → 硫化批 → 温压曲线 → 硫变仪读点 → 出模冷却 → 均匀性测 → 动平衡复检 → 出厂硫化签'
FORBID = 'F0累计/装罐/铅封/窑火硬度/试块破型/游丝等时/层压抽真空/鞣制灰碱'
PRODUCT = 'cc-tirecure-lab'

def rule_greens_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """生胎入模入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '草稿')
    return {
        "step": 1,
        "slug": 'greens',
        "title": '生胎入模',
        "table": 'green_tire',
        "status": status,
        "default_status": '草稿',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_greens_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """生胎入模阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_greens_entry(row)
    out = []
    if info["status"] in {"草稿", "试硫", "试排", "试压", "试灰", "试酸"}:
        out.append("生胎入模仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("生胎入模失败档禁止签发类写口")
    return out

def rule_batches_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """硫化批入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '试硫')
    return {
        "step": 2,
        "slug": 'batches',
        "title": '硫化批',
        "table": 'cure_batch',
        "status": status,
        "default_status": '试硫',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_batches_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """硫化批阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_batches_entry(row)
    out = []
    if info["status"] in {"草稿", "试硫", "试排", "试压", "试灰", "试酸"}:
        out.append("硫化批仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("硫化批失败档禁止签发类写口")
    return out

def rule_curves_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """温压曲线入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '待开')
    return {
        "step": 3,
        "slug": 'curves',
        "title": '温压曲线',
        "table": 'press_curve',
        "status": status,
        "default_status": '待开',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_curves_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """温压曲线阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_curves_entry(row)
    out = []
    if info["status"] in {"草稿", "试硫", "试排", "试压", "试灰", "试酸"}:
        out.append("温压曲线仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("温压曲线失败档禁止签发类写口")
    return out

def rule_rheos_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """硫变仪读点入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '未记')
    return {
        "step": 4,
        "slug": 'rheos',
        "title": '硫变仪读点',
        "table": 'rheometer_point',
        "status": status,
        "default_status": '未记',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_rheos_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """硫变仪读点阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_rheos_entry(row)
    out = []
    if info["status"] in {"草稿", "试硫", "试排", "试压", "试灰", "试酸"}:
        out.append("硫变仪读点仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("硫变仪读点失败档禁止签发类写口")
    return out

def rule_cools_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """出模冷却入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '降温中')
    return {
        "step": 5,
        "slug": 'cools',
        "title": '出模冷却',
        "table": 'demold_cool',
        "status": status,
        "default_status": '降温中',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_cools_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """出模冷却阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_cools_entry(row)
    out = []
    if info["status"] in {"草稿", "试硫", "试排", "试压", "试灰", "试酸"}:
        out.append("出模冷却仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("出模冷却失败档禁止签发类写口")
    return out

def rule_unifys_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """均匀性测入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '待测')
    return {
        "step": 6,
        "slug": 'unifys',
        "title": '均匀性测',
        "table": 'uniformity_check',
        "status": status,
        "default_status": '待测',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_unifys_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """均匀性测阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_unifys_entry(row)
    out = []
    if info["status"] in {"草稿", "试硫", "试排", "试压", "试灰", "试酸"}:
        out.append("均匀性测仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("均匀性测失败档禁止签发类写口")
    return out

def rule_balances_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """动平衡复检入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '未测')
    return {
        "step": 7,
        "slug": 'balances',
        "title": '动平衡复检',
        "table": 'balance_recheck',
        "status": status,
        "default_status": '未测',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_balances_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """动平衡复检阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_balances_entry(row)
    out = []
    if info["status"] in {"草稿", "试硫", "试排", "试压", "试灰", "试酸"}:
        out.append("动平衡复检仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("动平衡复检失败档禁止签发类写口")
    return out

def rule_certs_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """出厂硫化签入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '草稿')
    return {
        "step": 8,
        "slug": 'certs',
        "title": '出厂硫化签',
        "table": 'cure_cert',
        "status": status,
        "default_status": '草稿',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_certs_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """出厂硫化签阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_certs_entry(row)
    out = []
    if info["status"] in {"草稿", "试硫", "试排", "试压", "试灰", "试酸"}:
        out.append("出厂硫化签仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("出厂硫化签失败档禁止签发类写口")
    return out

def all_rule_entries() -> list[dict[str, Any]]:
    return [
        rule_greens_entry(),
        rule_batches_entry(),
        rule_curves_entry(),
        rule_rheos_entry(),
        rule_cools_entry(),
        rule_unifys_entry(),
        rule_balances_entry(),
        rule_certs_entry(),
    ]

def rules_bundle() -> dict[str, Any]:
    return {
        "product": PRODUCT,
        "chain": CHAIN,
        "forbid": FORBID,
        "entries": all_rule_entries(),
    }

