# -*- coding: utf-8 -*-
"""温区齐套门闩 · 分区未齐前禁写 EL 主档。

职责（cc-pvlamin-lab / ZONE-LAG-4）：
- 固化温区分区齐套判定与缺口明细；
- 甲路：分区不齐同事务挡 EL 主写，主边隐裂行与温区齐套血缘边同写零增；
- 乙路：旁路偷拍只落影子票，禁止不齐分区进入 EL 正式读集合；
- 争用：同炉同路由并发拍图至多一笔落库。
"""
from __future__ import annotations

import sqlite3
from typing import Any

from db import connect, now_iso

# 视为分区齐套的状态
COMPLETE_STATUS = {"已完成"}
ROUTE_MAIN = "main"
ROUTE_BYPASS = "bypass"


class ZoneIncomplete(Exception):
    """温区分区未齐套，禁止写 EL 主档 / 边框封装 / 签发预绑。"""


class ZoneComplete(Exception):
    """分区已齐套，旁路偷拍通道关闭，应走主路。"""


class ContentionConflict(Exception):
    """同炉同路由已有拍图落库，并发请求至多一笔。"""


def partition_detail(batch_no: str) -> dict[str, Any]:
    """返回某炉批号的固化分区齐套明细与缺口原因。"""
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, zone_no, batch_no, hold_c, status, note "
            "FROM cure_zone WHERE batch_no=? ORDER BY id ASC",
            (batch_no,),
        ).fetchall()
    zones: list[dict[str, Any]] = []
    complete_count = 0
    gaps: list[str] = []
    for r in rows:
        z = dict(r)
        is_gap = z.get("status") not in COMPLETE_STATUS
        z["gap"] = is_gap
        if is_gap:
            reason = f"分区{z['zone_no']}未齐套(状态={z.get('status')})"
            z["reason"] = reason
            gaps.append(reason)
        else:
            z["reason"] = ""
            complete_count += 1
        zones.append(z)
    expected = len(zones)
    complete = expected > 0 and complete_count == expected
    if expected == 0:
        gaps.append(f"批号{batch_no}无任何固化分区记录")
    return {
        "batch_no": batch_no,
        "complete": complete,
        "complete_count": complete_count,
        "expected_count": expected,
        "gap_count": expected - complete_count,
        "gap_reasons": gaps,
        "zones": zones,
    }


def assert_zones_complete(batch_no: str) -> dict[str, Any]:
    """齐套则返回明细；不齐抛 ZoneIncomplete（消息含缺口分区号）。"""
    detail = partition_detail(batch_no)
    if not detail["complete"]:
        missing = [z["zone_no"] for z in detail["zones"] if z["gap"]]
        tail = ",".join(missing) if missing else "无分区"
        raise ZoneIncomplete(
            f"温区分区未齐套({detail['complete_count']}/{detail['expected_count']})，"
            f"缺口分区={tail}；分区未齐前禁写EL主档"
        )
    return detail


def acquire_shot_lock(conn: sqlite3.Connection, batch_no: str, route: str, actor: str) -> None:
    """在给定事务内争取同炉同路由拍图锁；争用抛 ContentionConflict。"""
    try:
        conn.execute(
            "INSERT INTO el_shot_lock(batch_no, route, created_at) VALUES (?,?,?)",
            (batch_no, route, now_iso()),
        )
    except sqlite3.IntegrityError as exc:
        raise ContentionConflict(
            f"同炉{batch_no} {route}路已有拍图落库，并发拍图至多一笔"
        ) from exc


def write_lineage(conn: sqlite3.Connection, batch_no: str, el_id: int,
                  detail: dict[str, Any], actor: str) -> None:
    """同事务写温区齐套 → EL 主行血缘边。"""
    import json
    conn.execute(
        "INSERT INTO cure_lineage(batch_no, el_id, lineage_kind, zone_count, detail, actor, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (
            batch_no,
            el_id,
            "zone_kit_el_main",
            detail["complete_count"],
            json.dumps({"gap_reasons": detail["gap_reasons"], "zones": detail["zones"]},
                       ensure_ascii=False),
            actor,
            now_iso(),
        ),
    )


def archive_shadows(batch_no: str) -> int:
    """分区齐套后，把该炉不齐影子票转为只读归档。返回归档行数。"""
    with connect() as conn:
        cur = conn.execute(
            "UPDATE el_shadow SET archived=1 WHERE batch_no=? AND archived=0",
            (batch_no,),
        )
        conn.commit()
        return cur.rowcount


def gate_bundle(batch_no: str = "") -> dict[str, Any]:
    """固化目录 / EL 分镜附页 / 边框候审卡片共用的缺口视图。"""
    detail = partition_detail(batch_no) if batch_no else None
    bundle: dict[str, Any] = {
        "ref": batch_no,
        "zone_detail": detail,
    }
    if not batch_no:
        bundle.update({"shadows": [], "formal_els": [], "frame_card": None, "lineage": []})
        return bundle
    with connect() as conn:
        shadows = [dict(r) for r in conn.execute(
            "SELECT * FROM el_shadow WHERE batch_no=? ORDER BY id ASC", (batch_no,)
        ).fetchall()]
        lineage = [dict(r) for r in conn.execute(
            "SELECT * FROM cure_lineage WHERE batch_no=? ORDER BY id ASC", (batch_no,)
        ).fetchall()]
    # 边框候审卡片在 frames_svc 内实现，避免循环导入，函数内取
    from services import frames_svc
    bundle.update({
        "shadows": shadows,
        "formal_els": frames_svc.formal_el_set(batch_no),
        "frame_card": frames_svc.pending_card(batch_no),
        "lineage": lineage,
    })
    return bundle
