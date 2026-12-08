# -*- coding: utf-8 -*-
from __future__ import annotations
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(os.environ.get("PVLAMIN_DATA") or "/data")


def _db_path() -> Path:
    # 连接时动态读取，保证测试用例各自隔离的数据目录即时生效
    return Path(os.environ.get("PVLAMIN_DATA") or "/data") / "pvlamin.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS glass_inbound(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  glass_lot TEXT NOT NULL,
  vendor TEXT NOT NULL,
  thick_mm REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS string_layout(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  layout_no TEXT NOT NULL,
  glass_lot TEXT NOT NULL,
  cell_count REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS lamin_batch(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_no TEXT NOT NULL,
  layout_no TEXT NOT NULL,
  stack_pcs REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS vacuum_segment(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  vac_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  mbar REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS cure_zone(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  zone_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  hold_c REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS el_inspect(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  el_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  dark_pct REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS frame_pack(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  frame_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  seal_mm REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS lamin_cert(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cert_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  power_w REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL,
  role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  table_name TEXT, row_id INTEGER, action TEXT, detail TEXT, actor TEXT, created_at TEXT
);
-- 乙路：旁路拍图影子检测票（双写两轨：main/shadow 同票号）
CREATE TABLE IF NOT EXISTS el_shadow(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticket_no TEXT NOT NULL,
  track TEXT NOT NULL,
  el_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  dark_pct REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  archived INTEGER NOT NULL DEFAULT 0,
  created_at TEXT
);
-- 温区齐套 → EL 主行血缘边（同事务同写，跨表联查账实同源）
CREATE TABLE IF NOT EXISTS cure_lineage(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_no TEXT NOT NULL,
  el_id INTEGER,
  lineage_kind TEXT NOT NULL,
  zone_count INTEGER NOT NULL,
  detail TEXT,
  actor TEXT,
  created_at TEXT
);
-- 同炉拍图争用锁：同批号同路由至多一笔落库
CREATE TABLE IF NOT EXISTS el_shot_lock(
  batch_no TEXT NOT NULL,
  route TEXT NOT NULL,
  created_at TEXT,
  PRIMARY KEY(batch_no, route)
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    Path(os.environ.get("PVLAMIN_DATA") or "/data").mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_db_path(), timeout=30)
    conn.row_factory = sqlite3.Row
    # WAL + busy_timeout：同炉并发拍图串行化，争用落到行锁而非笼统 database locked
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def ensure_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.commit()


def audit(table: str, row_id: int, action: str, detail: str, actor: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
            (table, row_id, action, detail, actor, now_iso()),
        )
        conn.commit()
