# -*- coding: utf-8 -*-
"""cc-pvlamin-lab 公共测试夹具：隔离 sqlite 数据目录并挂接 backend 路径。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


@pytest.fixture()
def lab(tmp_path, monkeypatch):
    """每个用例一个全新数据目录，返回已播种的服务句柄。"""
    monkeypatch.setenv("PVLAMIN_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("LAB_FRONTEND", str(BACKEND.parent / "frontend"))
    # 延迟导入，确保环境变量先生效
    import db  # noqa: F401
    from seed import seed_data
    seed_data()
    from services import batches_svc, cures_svc, els_svc, frames_svc, certs_svc
    from services import zone_kit
    return {
        "batches": batches_svc,
        "cures": cures_svc,
        "els": els_svc,
        "frames": frames_svc,
        "certs": certs_svc,
        "zone_kit": zone_kit,
    }


@pytest.fixture()
def zone_lag_4(lab):
    """夹具 ZONE-LAG-4：同炉四个固化分区，Z4 滞后，齐套数 3/4。"""
    batch = "BAT-ZLAG4"
    lab["batches"].create_item(
        {"batch_no": batch, "layout_no": "LAY-ZLAG4", "stack_pcs": 4, "status": "正式"},
        "tester",
    )
    zone_ids = {}
    for i in range(1, 5):
        z = lab["cures"].create_item(
            {
                "zone_no": f"ZONE-LAG4-{i}",
                "batch_no": batch,
                "hold_c": 145.0,
                "status": "升温中",
            },
            "tester",
        )
        zone_ids[i] = z["id"]
    # 前三个分区齐套，第四个仍在升温（分区滞后）
    for i in range(1, 4):
        lab["cures"].update_status(zone_ids[i], "已完成", "tester")
    return {"batch": batch, "zone_ids": zone_ids}
