# -*- coding: utf-8 -*-
"""甲路 · 分区不齐则同事务挡 EL：主边隐裂行与温区齐套血缘边同写零增。

夹具 ZONE-LAG-4：四个固化分区只齐套三个，EL 主档在齐套前禁写。
"""
from __future__ import annotations

import pytest


def _el_count(els_svc, batch: str) -> int:
    return sum(1 for r in els_svc.list_items(500) if r["batch_no"] == batch)


def test_甲1_分区不齐_EL主表不加行(lab, zone_lag_4):
    batch = zone_lag_4["batch"]
    from services.zone_kit import ZoneIncomplete

    before = _el_count(lab["els"], batch)
    # 隐裂检测席提交主路（route 默认 main）写口：必须被挡
    with pytest.raises(ZoneIncomplete) as ei:
        lab["els"].create_item(
            {"el_no": "EL-A-1", "batch_no": batch, "dark_pct": 1.2, "status": "待测"},
            "tester",
        )
    # EL 计数冻结：主表零增
    assert _el_count(lab["els"], batch) == before == 0
    # 缺口原因可读
    assert "ZONE-LAG4-4" in str(ei.value)


def test_甲2_失败场景_主行已有温区仍示分区缺(lab, zone_lag_4):
    """失败测甲：即使已有三个齐套温区，第四分区滞后仍判定不齐并挡写。"""
    batch = zone_lag_4["batch"]
    from services.zone_kit import partition_detail

    detail = partition_detail(batch)
    assert detail["complete"] is False
    assert detail["complete_count"] == 3
    assert detail["expected_count"] == 4
    lag = [z for z in detail["zones"] if z["zone_no"] == "ZONE-LAG4-4"][0]
    assert lag["gap"] is True
    assert lag["reason"]


def test_甲3_齐套后同事务双写_主行与血缘边(lab, zone_lag_4):
    """分区齐套后放行：EL 主边隐裂行与温区齐套血缘边同事务同写、账实同源。"""
    batch = zone_lag_4["batch"]
    # 补齐滞后分区
    lab["cures"].update_status(zone_lag_4["zone_ids"][4], "已完成", "tester")
    from services.zone_kit import partition_detail
    assert partition_detail(batch)["complete"] is True

    item = lab["els"].create_item(
        {"el_no": "EL-A-OK", "batch_no": batch, "dark_pct": 0.8, "status": "已完成"},
        "tester",
    )
    # 主表加行
    assert _el_count(lab["els"], batch) == 1

    # 血缘边同写：一条 EL 主行对应一条齐套血缘，跨表联查同源
    from db import connect
    with connect() as conn:
        edge = conn.execute(
            "SELECT * FROM cure_lineage WHERE batch_no=? AND el_id=?",
            (batch, item["id"]),
        ).fetchone()
    assert edge is not None
    assert dict(edge)["lineage_kind"] == "zone_kit_el_main"


def test_甲4_不齐时血缘边也零增(lab, zone_lag_4):
    """主边零增时血缘边同写零增：不允许只留血缘不留主行。"""
    batch = zone_lag_4["batch"]
    from services.zone_kit import ZoneIncomplete
    from db import connect

    with pytest.raises(ZoneIncomplete):
        lab["els"].create_item(
            {"el_no": "EL-A-BLOCK", "batch_no": batch, "dark_pct": 2.0, "status": "待测"},
            "tester",
        )
    with connect() as conn:
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM cure_lineage WHERE batch_no=?", (batch,)
        ).fetchone()["c"]
    assert n == 0


def test_甲5_边框在不齐时拉EL结果集为空(lab, zone_lag_4):
    """边框封装席在温区不齐时拉 EL 正式读集合必须为空。"""
    batch = zone_lag_4["batch"]
    # 即便旁路/任何途径有数据，正式读集合也不得纳入不齐分区
    formal = lab["frames"].formal_el_set(batch)
    assert formal == []
