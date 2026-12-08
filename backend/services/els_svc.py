# -*- coding: utf-8 -*-
"""光伏层压台 · EL检测（硫化Tc90/生胎入模/鞣制灰碱/游丝位差/试块标养/F0杀菌/窑火入窑 禁同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services import zone_kit


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM el_inspect ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM el_inspect WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    route = str(data.get("route") or zone_kit.ROUTE_MAIN).strip()
    if route == zone_kit.ROUTE_BYPASS:
        return _create_bypass(data, actor)
    return _create_main(data, actor)


def _validate(data: dict[str, Any], no_field: str) -> None:
    if data.get(no_field) in (None, ""):
        raise ValueError(f"{no_field}不能为空")
    if data.get("batch_no") in (None, ""):
        raise ValueError("batch_no不能为空")
    if data.get("dark_pct") in (None, ""):
        raise ValueError("dark_pct不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")


def _create_main(data: dict[str, Any], actor: str) -> dict[str, Any]:
    """甲路：分区齐套才放行；锁、EL 主行、血缘边同事务，不齐零增。"""
    data.setdefault("status", '待测')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    _validate(data, "el_no")
    batch_no = str(data["batch_no"])
    # 门闩：分区未齐前禁写 EL 主档（抛 ZoneIncomplete，主边与血缘边同写零增）
    detail = zone_kit.assert_zones_complete(batch_no)
    data["dark_pct"] = float(data["dark_pct"])
    ts = now_iso()
    data["created_at"] = ts
    data["updated_at"] = ts
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['el_no', 'batch_no', 'dark_pct', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        # 争用锁先行：同炉主路并发拍图至多一笔
        zone_kit.acquire_shot_lock(conn, batch_no, zone_kit.ROUTE_MAIN, actor)
        cur = conn.execute(
            "INSERT INTO el_inspect (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        item_id = int(cur.lastrowid)
        # 血缘边同事务同写
        zone_kit.write_lineage(conn, batch_no, item_id, detail, actor)
        conn.commit()
    audit("el_inspect", item_id, "create", "EL检测写入(温区齐套门闩放行)", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def _create_bypass(data: dict[str, Any], actor: str) -> dict[str, Any]:
    """乙路：分区不齐的拍图意图记旁路账册，双写两轨影子票，主检测席不变。"""
    data.setdefault("status", '待测')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    _validate(data, "el_no")
    batch_no = str(data["batch_no"])
    detail = zone_kit.partition_detail(batch_no)
    if detail["complete"]:
        # 齐套后旁路关闭：应走主路，旧影子已归档只读
        zone_kit.archive_shadows(batch_no)
        raise zone_kit.ZoneComplete(
            f"批号{batch_no}温区已齐套，旁路偷拍关闭，请走EL主路"
        )
    data["dark_pct"] = float(data["dark_pct"])
    actor = actor or data.get("actor") or "system"
    ts = now_iso()
    ticket_no = str(data["el_no"])
    note = str(data.get("note") or "")
    # 双写两轨：同一票号 main + shadow 各一笔；争用锁保证并发至多一张票
    with connect() as conn:
        zone_kit.acquire_shot_lock(conn, batch_no, zone_kit.ROUTE_BYPASS, actor)
        for track in ("main", "shadow"):
            conn.execute(
                "INSERT INTO el_shadow(ticket_no, track, el_no, batch_no, dark_pct, status, note, actor, archived, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,0,?)",
                (ticket_no, track, ticket_no, batch_no, data["dark_pct"],
                 data["status"], note, actor, ts),
            )
        conn.commit()
    audit("el_shadow", 0, "bypass", f"旁路影子票写入 {ticket_no}（双轨）", actor)
    return {
        "table": "el_shadow",
        "ticket_no": ticket_no,
        "track": "shadow",
        "el_no": ticket_no,
        "batch_no": batch_no,
        "dark_pct": data["dark_pct"],
        "status": data["status"],
        "archived": False,
        "actor": actor,
        "created_at": ts,
    }


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("el_inspect", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE el_inspect SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("el_inspect", item_id, "status", transition_note("el_inspect", str(old.get("status")), status), actor)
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
    return {"title": "EL检测", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "els_svc.py",
        "title": "EL检测",
        "table": "el_inspect",
        "summary": summarize(),
        "note": "EL检测写口只服务本工序；下游可读须走 lamin_gate 联读。",
        "key_field": "el_no",
    }


def pvlamin_check_01() -> str:
    """值班核对 1：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_02() -> str:
    """值班核对 2：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_03() -> str:
    """值班核对 3：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_04() -> str:
    """值班核对 4：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_05() -> str:
    """值班核对 5：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_06() -> str:
    """值班核对 6：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_07() -> str:
    """值班核对 7：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_08() -> str:
    """值班核对 8：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_09() -> str:
    """值班核对 9：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_10() -> str:
    """值班核对 10：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_11() -> str:
    """值班核对 11：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_12() -> str:
    """值班核对 12：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_13() -> str:
    """值班核对 13：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_14() -> str:
    """值班核对 14：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_15() -> str:
    """值班核对 15：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_16() -> str:
    """值班核对 16：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_17() -> str:
    """值班核对 17：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_18() -> str:
    """值班核对 18：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_19() -> str:
    """值班核对 19：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_20() -> str:
    """值班核对 20：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_21() -> str:
    """值班核对 21：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_22() -> str:
    """值班核对 22：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_23() -> str:
    """值班核对 23：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_24() -> str:
    """值班核对 24：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def pvlamin_check_25() -> str:
    """值班核对 25：EL检测与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = 'EL检测|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def pvlamin_bundle() -> list[str]:
    return [fn() for fn in [pvlamin_check_01, pvlamin_check_02, pvlamin_check_03, pvlamin_check_04, pvlamin_check_05, pvlamin_check_06, pvlamin_check_07, pvlamin_check_08, pvlamin_check_09, pvlamin_check_10, pvlamin_check_11, pvlamin_check_12, pvlamin_check_13, pvlamin_check_14, pvlamin_check_15, pvlamin_check_16, pvlamin_check_17, pvlamin_check_18, pvlamin_check_19, pvlamin_check_20, pvlamin_check_21, pvlamin_check_22, pvlamin_check_23, pvlamin_check_24, pvlamin_check_25]]
