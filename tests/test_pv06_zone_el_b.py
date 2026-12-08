# -*- coding: utf-8 -*-
"""乙路 · 拍图意图旁路账册：双写两轨影子检测票，主隐裂检测席不变。

分区不齐时偷拍只进旁路影子；分区齐套后边框改读已齐温区集合，
不齐影子进只读归档，禁止不齐分区进入 EL 正式读集合。
"""
from __future__ import annotations

import pytest


def test_乙1_旁路偷拍写影子双轨_主表不变(lab, zone_lag_4):
    batch = zone_lag_4["batch"]
    before_main = len(lab["els"].list_items(500))

    ticket = lab["els"].create_item(
        {
            "el_no": "EL-B-SHOT",
            "batch_no": batch,
            "dark_pct": 3.3,
            "status": "待测",
            "route": "bypass",
            "track": "shadow",
        },
        "tester",
    )
    # 影子票返回影子标识，主隐裂检测席不变
    assert ticket["table"] == "el_shadow"
    assert ticket["track"] == "shadow"
    assert ticket["archived"] is False
    assert len(lab["els"].list_items(500)) == before_main

    from db import connect
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM el_shadow WHERE batch_no=?", (batch,)
        ).fetchall()
    # 双写两轨：主轨 + 影子轨各一笔，同一票号
    tracks = {r["track"] for r in rows}
    assert tracks == {"main", "shadow"}
    assert len({r["ticket_no"] for r in rows}) == 1


def test_乙2_不齐影子禁止进入EL正式读集合(lab, zone_lag_4):
    batch = zone_lag_4["batch"]
    lab["els"].create_item(
        {
            "el_no": "EL-B-SHOT2",
            "batch_no": batch,
            "dark_pct": 4.1,
            "status": "待测",
            "route": "bypass",
        },
        "tester",
    )
    # 边框封装席正式读集合为空：影子不可充当正式 EL
    assert lab["frames"].formal_el_set(batch) == []


def test_乙3_失败测乙_边框候审不得把不齐隐裂判成可封装(lab, zone_lag_4):
    """失败测乙：候审判定不得把不齐隐裂认成可封装（假绿必须红）。"""
    batch = zone_lag_4["batch"]
    lab["els"].create_item(
        {
            "el_no": "EL-B-GREEN",
            "batch_no": batch,
            "dark_pct": 0.1,
            "status": "已完成",
            "route": "bypass",
        },
        "tester",
    )
    card = lab["frames"].pending_card(batch)
    assert card["packable"] is False
    assert any("分区" in r or "齐套" in r for r in card["reasons"])

    # 直接尝试写边框必须被拒，杜绝假绿
    from services.zone_kit import ZoneIncomplete
    with pytest.raises(ZoneIncomplete):
        lab["frames"].create_item(
            {"frame_no": "FRM-B-1", "batch_no": batch, "seal_mm": 12.0, "status": "未封"},
            "tester",
        )


def test_乙4_齐套后影子进只读归档_边框改读已齐集合(lab, zone_lag_4):
    batch = zone_lag_4["batch"]
    lab["els"].create_item(
        {
            "el_no": "EL-B-ARC",
            "batch_no": batch,
            "dark_pct": 2.2,
            "status": "待测",
            "route": "bypass",
        },
        "tester",
    )
    # 齐套
    lab["cures"].update_status(zone_lag_4["zone_ids"][4], "已完成", "tester")

    # 齐套后再走旁路偷拍应被拒：旁路只服务不齐时点
    from services.zone_kit import ZoneComplete
    with pytest.raises(ZoneComplete):
        lab["els"].create_item(
            {
                "el_no": "EL-B-LATE",
                "batch_no": batch,
                "dark_pct": 1.1,
                "status": "待测",
                "route": "bypass",
            },
            "tester",
        )

    # 旧影子已归档只读
    from db import connect
    with connect() as conn:
        rows = conn.execute(
            "SELECT DISTINCT archived FROM el_shadow WHERE batch_no=?", (batch,)
        ).fetchall()
    assert {r["archived"] for r in rows} == {1}

    # 齐套后写入正式 EL，边框改读已齐温区集合 → 正式集非空
    lab["els"].create_item(
        {"el_no": "EL-B-FORMAL", "batch_no": batch, "dark_pct": 0.5, "status": "已完成"},
        "tester",
    )
    formal = lab["frames"].formal_el_set(batch)
    assert len(formal) == 1
    assert formal[0]["el_no"] == "EL-B-FORMAL"


def test_乙5_无固化记录的批号同样判不齐(lab):
    """没有任何固化分区记录时，EL 主路与边框均判不齐。"""
    batch = "BAT-NO-ZONE"
    from services.zone_kit import ZoneIncomplete, partition_detail
    detail = partition_detail(batch)
    assert detail["complete"] is False
    assert detail["expected_count"] == 0
    with pytest.raises(ZoneIncomplete):
        lab["els"].create_item(
            {"el_no": "EL-X", "batch_no": batch, "dark_pct": 1.0, "status": "待测"},
            "tester",
        )
