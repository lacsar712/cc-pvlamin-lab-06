# -*- coding: utf-8 -*-
"""联读门闩 · 光伏层压台。"""
from __future__ import annotations
from typing import Any
from db import connect
from services import zone_kit


def snapshot(ref: str = "") -> dict[str, Any]:
    with connect() as conn:
        packs = {
        "glasses": conn.execute("SELECT * FROM glass_inbound ORDER BY id DESC LIMIT 8").fetchall(),
        "strings": conn.execute("SELECT * FROM string_layout ORDER BY id DESC LIMIT 8").fetchall(),
        "batches": conn.execute("SELECT * FROM lamin_batch ORDER BY id DESC LIMIT 8").fetchall(),
        "vacuums": conn.execute("SELECT * FROM vacuum_segment ORDER BY id DESC LIMIT 8").fetchall(),
        "cures": conn.execute("SELECT * FROM cure_zone ORDER BY id DESC LIMIT 8").fetchall(),
        "els": conn.execute("SELECT * FROM el_inspect ORDER BY id DESC LIMIT 8").fetchall(),
        "frames": conn.execute("SELECT * FROM frame_pack ORDER BY id DESC LIMIT 8").fetchall(),
        "certs": conn.execute("SELECT * FROM lamin_cert ORDER BY id DESC LIMIT 8").fetchall(),
        }
    out = {k: [dict(r) for r in rows] for k, rows in packs.items()}
    checks = []
    for k, rows in out.items():
        ok = bool(rows)
        checks.append({
            "title": k,
            "ok": ok,
            "detail": ("已有记录" if ok else "尚无记录") + (f" · 引用={ref}" if ref else ""),
        })
    # 温区分区缺口：固化目录 / EL 分镜附页 / 边框候审卡片三处共用同一缺口视图
    zone_gate = zone_kit.gate_bundle(ref) if ref else None
    if zone_gate and zone_gate.get("zone_detail"):
        zd = zone_gate["zone_detail"]
        checks.append({
            "title": "温区齐套",
            "ok": bool(zd["complete"]),
            "detail": f"{zd['complete_count']}/{zd['expected_count']} 分区齐套"
                      + ("" if zd["complete"] else " · 缺口=" + ",".join(
                          z["zone_no"] for z in zd["zones"] if z["gap"]))
                      + (f" · 引用={ref}" if ref else ""),
        })
        checks.append({
            "title": "EL正式读集合",
            "ok": bool(zone_gate.get("formal_els")),
            "detail": f"正式EL {len(zone_gate.get('formal_els') or [])} 笔 · "
                      f"影子票 {len(zone_gate.get('shadows') or [])} 笔(只读)"
                      + (f" · 引用={ref}" if ref else ""),
        })
        card = zone_gate.get("frame_card")
        if card:
            checks.append({
                "title": "边框候审",
                "ok": bool(card["packable"]),
                "detail": "可封装" if card["packable"] else "候审阻断 · " + "；".join(card["reasons"]),
            })
    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "zone_gate": zone_gate,
        "rules": rules_bundle(),
        "readiness": {
            "summary_zh": "联读齐套概览（温区分区未齐前禁写 EL 主档；固化目录/EL分镜/边框候审同显缺口）",
            "checks": checks,
        },
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"]:
            items.append({"kind": "缺册", "ref": c["title"], "text": c["detail"]})
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试硫", "试排", "试压", "试灰", "试酸", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {"title": '光伏层压台', "triage": t, "chain": '玻璃到料 → 串焊排版 → 层压批 → 抽真空段 → 固化温区 → EL 检测 → 边框封装 → 出厂层压签', "rules": rules_bundle()}
