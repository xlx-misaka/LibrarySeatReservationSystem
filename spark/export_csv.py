"""导出单座位时间区间，区间统一左闭右开。"""
import argparse
import csv
import math
import sqlite3
import time
from datetime import datetime
from pathlib import Path

FIELDS = "round_id is_simulated kind start end".split()


def export(out, database=None, simulated=0, minute=30, name="live", until=None, virtual=False, since=None):
    rows = []
    width = minute * 60

    def add(kind, start, end=None):
        if exporting_db:
            if end is None:
                if start < lower or start >= stop:
                    return
            else:
                start, end = max(lower, start), min(stop, end)
                if end <= start:
                    return
        rows.append((rid, sim, kind, start, start if end is None else end))

    exporting_db = bool(database)
    if database:
        lower = 0 if since is None else since
        now = time.time()
        stop = now if until is None else until
        if not (math.isfinite(lower) and 0 <= lower < stop <= now):
            raise ValueError("采集范围必须满足 0 ≤ since < until ≤ 当前时间")
        rid, sim = name, int(virtual)
        c = sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)
        c.execute("BEGIN")
        for start, end in c.execute("SELECT start,end FROM sessions"):
            add("session", start, end if end is not None else stop)
        for ts, reason in c.execute("SELECT ts,reason FROM events WHERE reason IN ('签到','争用')"):
            add("checkin" if reason == "签到" else "conflict", ts)
        samples = c.execute("SELECT ts,online,valid,occupied FROM seat_readings ORDER BY ts,id").fetchall()
        for i, (ts, online, valid, occupied) in enumerate(samples):
            nxt = samples[i+1][0] if i+1 < len(samples) else stop
            end = nxt if nxt-ts <= 1.5 else ts+1
            if not online:
                add("offline", ts, nxt)
            else:
                kind = ("busy" if occupied else "idle") if valid and occupied is not None else "unknown"
                add(kind, ts, end)
                if nxt > end:
                    add("offline", end, nxt)
        c.close()
        if rows:
            add("round", lower if since is not None else min(x[3] for x in rows), stop)
    exporting_db = False

    for i in range(simulated):
        rid, sim = f"sim{i:03}", 1
        base = datetime(2025, 1, 1, 9).timestamp() + i*86400
        add("round", base, base+12*width)
        for j, rate in enumerate([1/3, .5, .85, .9, .15, 0, .4, .82, .95, .2, .1, .75]):
            t = base + j*width
            if j == 0:
                add("session", base+width*2/3, base+width*1.5)
                add("checkin", base+width*2/3)
            if j >= 2 and rate:
                add("session", t, t+width*rate)
                add("checkin", t)
            if rate >= .7 or j in (1, 6):
                for k in range(1+i%2):
                    add("conflict", t+2+k)
            add("busy", t, t+width*.4)
            add("idle", t+width*.4, t+width*.8)
            add("offline", t+width*.8, t+width)
    if not rows:
        raise ValueError("没有记录，请先联调或指定 --simulate 4")
    with open(out, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(FIELDS)
        writer.writerows(rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--db")
    p.add_argument("--since", type=float, help="本轮起点，Unix 秒，包含")
    p.add_argument("--until", type=float, help="本轮终点，Unix 秒，不包含")
    p.add_argument("--virtual", action="store_true", help="数据库来自虚拟设备")
    p.add_argument("--round", default="live")
    p.add_argument("--simulate", type=int, default=0)
    p.add_argument("--minutes", type=int, choices=[1, 30], default=30)
    p.add_argument("--out", default="records.csv")
    a = p.parse_args()
    if (a.since is not None or a.until is not None) and not a.db:
        p.error("--since 和 --until 仅用于数据库导出")
    export(a.out, a.db, a.simulate, a.minutes, a.round, until=a.until,
           virtual=a.virtual, since=a.since)
