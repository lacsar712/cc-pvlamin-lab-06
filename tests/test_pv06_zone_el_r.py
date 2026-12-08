# -*- coding: utf-8 -*-
"""争用 · 同炉双工位并发拍图至多一笔落库；半修入口路由不救封装假绿与争用红。"""
from __future__ import annotations

import threading

import pytest


def _make_complete_batch(lab, batch: str, zones: int = 2) -> None:
    lab["batches"].create_item(
        {"batch_no": batch, "layout_no": "LAY-R", "stack_pcs": zones, "status": "正式"},
        "tester",
    )
    ids = []
    for i in range(1, zones + 1):
        z = lab["cures"].create_item(
            {
                "zone_no": f"ZONE-R-{i}",
                "batch_no": batch,
                "hold_c": 140.0,
                "status": "升温中",
            },
            "tester",
        )
        ids.append(z["id"])
    for zid in ids:
        lab["cures"].update_status(zid, "已完成", "tester")


def test_R1_同炉两侧并发拍隐裂_主表至多一笔(lab):
    batch = "BAT-RACE-1"
    _make_complete_batch(lab, batch)
    results: list[dict] = []
    errors: list[Exception] = []

    barrier = threading.Barrier(2)

    def shot(seq: int) -> None:
        barrier.wait()
        try:
            item = lab["els"].create_item(
                {
                    "el_no": f"EL-RACE-{seq}",
                    "batch_no": batch,
                    "dark_pct": 0.9,
                    "status": "已完成",
                },
                f"station-{seq}",
            )
            results.append(item)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    t1 = threading.Thread(target=shot, args=(1,))
    t2 = threading.Thread(target=shot, args=(2,))
    t1.start(); t2.start()
    t1.join(); t2.join()

    from db import connect
    with connect() as conn:
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM el_inspect WHERE batch_no=?", (batch,)
        ).fetchone()["c"]
    # 至多一笔落库：一胜一负
    assert n == 1
    assert len(results) == 1
    assert len(errors) == 1
    from services.zone_kit import ContentionConflict
    assert isinstance(errors[0], ContentionConflict)


def test_R2_旁路双轨并发也至多一笔影子票(lab, zone_lag_4):
    batch = zone_lag_4["batch"]
    results, errors = [], []
    barrier = threading.Barrier(2)

    def shot(seq: int) -> None:
        barrier.wait()
        try:
            results.append(
                lab["els"].create_item(
                    {
                        "el_no": f"EL-BRACE-{seq}",
                        "batch_no": batch,
                        "dark_pct": 1.5,
                        "status": "待测",
                        "route": "bypass",
                    },
                    f"station-{seq}",
                )
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    t1 = threading.Thread(target=shot, args=(1,))
    t2 = threading.Thread(target=shot, args=(2,))
    t1.start(); t2.start()
    t1.join(); t2.join()

    from db import connect
    with connect() as conn:
        tickets = conn.execute(
            "SELECT COUNT(DISTINCT ticket_no) AS c FROM el_shadow WHERE batch_no=?",
            (batch,),
        ).fetchone()["c"]
        main_rows = conn.execute(
            "SELECT COUNT(*) AS c FROM el_inspect WHERE batch_no=?", (batch,)
        ).fetchone()["c"]
    assert tickets == 1
    assert main_rows == 0
    assert len(results) == 1
    assert len(errors) == 1


def test_R3_半修隐裂入口路由不救封装假绿(lab, zone_lag_4):
    """只修 EL 入口（半修）而不修边框门闩时，封装假绿依旧红：本用例钉死边框自有门闩。"""
    batch = zone_lag_4["batch"]
    # 旁路影子存在，边框候审卡片必须独立判定为不可封装
    lab["els"].create_item(
        {
            "el_no": "EL-HALF",
            "batch_no": batch,
            "dark_pct": 0.2,
            "status": "已完成",
            "route": "bypass",
        },
        "tester",
    )
    card = lab["frames"].pending_card(batch)
    assert card["packable"] is False
    from services.zone_kit import ZoneIncomplete
    with pytest.raises(ZoneIncomplete):
        lab["frames"].create_item(
            {"frame_no": "FRM-HALF", "batch_no": batch, "seal_mm": 9.0, "status": "未封"},
            "tester",
        )


def test_R4_签发模块不齐不得预绑(lab, zone_lag_4):
    batch = zone_lag_4["batch"]
    from services.zone_kit import ZoneIncomplete
    with pytest.raises(ZoneIncomplete):
        lab["certs"].create_item(
            {"cert_no": "CERT-R4", "batch_no": batch, "power_w": 450.0, "status": "草稿"},
            "tester",
        )
