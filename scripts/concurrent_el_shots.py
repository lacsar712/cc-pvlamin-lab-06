# -*- coding: utf-8 -*-
"""不齐 EL 并发双请求脚本 · 双会话拍图（ZONE-LAG-4 争用验证）。

用法：
  python3 scripts/concurrent_el_shots.py                     # 默认 http://127.0.0.1:14505
  python3 scripts/concurrent_el_shots.py --base http://127.0.0.1:14500 --route bypass
  python3 scripts/concurrent_el_shots.py --batch BAT-ZLAG4 --route main

两个独立会话各自登录 dispatcher，经 Barrier 同时发拍图请求，
断言同炉同路由至多一笔落库（一胜一 409）。
脚本不依赖第三方库，仅用标准库 urllib。
"""
from __future__ import annotations

import argparse
import json
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field


def _post(base: str, path: str, body: dict, token: str | None = None) -> tuple[int, dict]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(base.rstrip("/") + path, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("X-Pvlamin-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except Exception:
            payload = {"error": "non-json"}
        return exc.code, payload


def login(base: str) -> str:
    status, payload = _post(base, "/api/login",
                            {"username": "dispatcher", "password": "pvlamin"})
    if status != 200 or "token" not in payload:
        raise RuntimeError(f"登录失败: {status} {payload}")
    return payload["token"]


@dataclass
class ShotResult:
    station: int
    status: int
    payload: dict


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:14505")
    ap.add_argument("--batch", default="BAT-ZLAG4")
    ap.add_argument("--route", choices=["main", "bypass"], default="bypass")
    args = ap.parse_args()

    # 双会话：各自独立登录，各持各的 token
    token_a = login(args.base)
    token_b = login(args.base)
    barrier = threading.Barrier(2)
    results: list[ShotResult] = []

    def shot(station: int, token: str) -> None:
        barrier.wait()
        body = {
            "el_no": f"EL-CONC-{args.route}-{station}",
            "batch_no": args.batch,
            "dark_pct": 1.3,
            "status": "待测",
            "route": args.route,
        }
        status, payload = _post(args.base, "/api/els", body, token)
        results.append(ShotResult(station, status, payload))

    t1 = threading.Thread(target=shot, args=(1, token_a))
    t2 = threading.Thread(target=shot, args=(2, token_b))
    t1.start(); t2.start()
    t1.join(); t2.join()

    results.sort(key=lambda r: r.station)
    ok = [r for r in results if r.status == 200]
    blocked = [r for r in results if r.status == 409]
    for r in results:
        print(f"station-{r.station} HTTP {r.status} :: {json.dumps(r.payload, ensure_ascii=False)}")

    print(f"\n落库成功 {len(ok)} 笔，争用拦截 {len(blocked)} 笔")
    if len(ok) == 1 and len(blocked) == 1:
        print("PASS：同炉双工位并发拍图至多一笔落库")
        return 0
    print("FAIL：并发约束未生效（应恰好一胜一 409）")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
