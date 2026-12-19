"""所有外部输入经同一个 SQLite 写事务串行处理。"""
import json
import math
import re
import time

import config as cfg
import db

LIGHT = dict(FREE="green", RESERVED="green", ACTIVE="red",
             AWAY="yellow_blink", VERIFY="purple_verify")


def uid(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-fA-F]{2,20}", value):
        raise ValueError("UID 需为 2–20 位十六进制字符")
    return value.upper()


def number(x):
    return type(x) in (float, int) and abs(x) < 1e100


def seat(c):
    return c.execute("SELECT * FROM seat").fetchone()


def active(c):
    return c.execute("SELECT * FROM sessions WHERE end IS NULL").fetchone()


def pending(c, t):
    return c.execute("""SELECT * FROM reservations WHERE status='pending'
                      AND start<=? ORDER BY start LIMIT 1""", (t,)).fetchone()


def log(c, t, reason, card=None, new=None, event=None, ack=None):
    old = seat(c)["state"]
    c.execute("""INSERT INTO events(ts,old_state,new_state,reason,card_uid,event_id,ack)
              VALUES(?,?,?,?,?,?,?)""", (t, old, new or old, reason, card, event, ack))
    if new and old != new:
        c.execute("UPDATE seat SET state=?", (new,))


def fresh(s, t):
    return s["online"] and not s["failures"] and 0 <= t - s["last_sample"] <= cfg.FRESH


def empty(s, t):
    # 已确认空置后若又出现一次近距离读数，也先阻止释放。
    return fresh(s, t) and s["valid"] and s["physical"] == 0 and s["candidate"] == 0


def due(r):
    return min(r["end"], r["start"] + cfg.CHECKIN)


def timeout(a):
    if a["away_since"] is not None:
        return min(a["deadline"], a["away_since"] + cfg.AWAY)
    return a["deadline"]


def finish(c, t, reason):
    c.execute("UPDATE sessions SET end=?,reason=? WHERE end IS NULL", (t, reason))


def reconcile(c, t, action=None, card=None, event=None, ok=True):
    s, a, r = seat(c), active(c), pending(c, t)
    clear = empty(s, t)
    reason = action
    if a:
        card = card or a["card_uid"]
        if t >= timeout(a):
            if clear:
                reason = "使用超时释放" if t >= a["deadline"] else "暂离超时释放"
                finish(c, t, reason)
                a = None
            else:
                state = "VERIFY"
                reason = reason or "超时等待确认空置"
        elif fresh(s, t) and s["physical"] == 1:
            if not a["seated"]:
                c.execute("UPDATE sessions SET seated=1 WHERE end IS NULL")
            if a["away_since"] is not None:
                c.execute("UPDATE sessions SET away_since=NULL WHERE end IS NULL")
                reason = reason or "按时返回"
            state = "ACTIVE"
        elif a["away_since"] is not None:
            state = "AWAY"
        elif clear and a["seated"]:
            c.execute("UPDATE sessions SET away_since=? WHERE end IS NULL", (t,))
            state = "AWAY"
            reason = reason or "暂离"
        else:
            state = "ACTIVE"
    if not a:
        while r and t >= due(r) and clear:
            c.execute("UPDATE reservations SET status='expired' WHERE id=?", (r["id"],))
            log(c, t, "未签到超时", r["card_uid"])
            r = pending(c, t)
            reason = reason or "预约超时释放"
        # 无效读数或短暂抖动不改变已开放状态，但不能据此签退放行或超时释放。
        stable = (fresh(s, t) and s["physical"] == 0 and s["state"] in ("FREE", "RESERVED")
                  and not (r and t >= due(r)))
        if not clear and not stable:
            state = "VERIFY"
        else:
            state = "RESERVED" if r else "FREE"
    ack = None
    if event:
        ack = dict(event_id=event, seat_id=1, ok=ok, reason=reason, state=state,
                   color=("blue" if action == "签退" else "green") if ok else "red")
    if action or state != s["state"] or (reason and reason.endswith("释放")):
        log(c, t, reason or {"FREE": "确认空置", "RESERVED": "进入签到窗口",
            "VERIFY": "等待核实"}.get(state, "状态更新"), card, state, event,
            json.dumps(ack) if ack else None)
    return ack


def reserve(card, start, end, now=None):
    card = uid(card)
    with db.transaction() as c:
        t = time.time() if now is None else now
        if (not all(map(number, (start, end))) or not 0 <= start < end <= 253402300799
                or min(end, start + cfg.CHECKIN) <= t):
            raise ValueError("预约时间不合法或签到窗口已过")
        reconcile(c, t)
        if c.execute("""SELECT 1 FROM reservations WHERE status='pending' AND start<? AND end>?
                     UNION ALL SELECT 1 FROM sessions WHERE end IS NULL AND deadline>?""",
                     (end, start, start)).fetchone() or (active(c) and start <= t):
            raise ValueError("预约时段冲突")
        c.execute("INSERT INTO reservations(card_uid,start,end) VALUES(?,?,?)", (card, start, end))
        reconcile(c, t, "预约", card)


def swipe(msg, now=None):
    event = msg.get("event_id")
    if (msg.get("seat_id") != 1 or not isinstance(event, str) or not 1 <= len(event) <= 128
            or not number(msg.get("ts"))):
        raise ValueError("刷卡消息格式错误")
    card = uid(msg.get("card_uid"))
    with db.transaction() as c:
        prev = c.execute("SELECT ack FROM events WHERE event_id=?", (event,)).fetchone()
        if prev:
            return json.loads(prev[0])
        t = time.time() if now is None else now
        reconcile(c, t)
        a, r = active(c), pending(c, t)
        if a and a["card_uid"] == card:
            finish(c, t, "签退")
            action = "签退"
        elif a or (r and r["card_uid"] != card):
            action = "争用"
        elif not empty(seat(c), t):
            action = "待核实"
        else:
            if r:
                deadline = r["end"]
                c.execute("UPDATE reservations SET status='used' WHERE id=?", (r["id"],))
            else:
                next_start = c.execute("SELECT min(start) FROM reservations WHERE status='pending'").fetchone()[0]
                deadline = min(t + cfg.USE, next_start or math.inf)
            c.execute("INSERT INTO sessions(card_uid,reservation_id,start,deadline) VALUES(?,?,?,?)",
                      (card, r and r["id"], t, deadline))
            action = "签到"
        return reconcile(c, t, action, card, event, action in ("签到", "签退"))


def validate(d):
    if (not isinstance(d, dict) or d.get("seat_id") != 1 or type(d.get("valid")) != bool
            or type(d.get("occupied")) != bool or type(d.get("uptime_ms")) != int
            or not 0 <= d["uptime_ms"] <= 4294967295 or d.get("indicator") not in LIGHT.values()
            or (d["valid"] and (not number(d.get("distance_cm")) or d["distance_cm"] <= 0))):
        raise ValueError("B 板读数异常")
    return d


def sample(d, now=None):
    if d is not None:
        validate(d)
    with db.transaction() as c:
        t = time.time() if now is None else now
        s = seat(c)
        if d is None:
            failures = s["failures"] + 1
            offline = failures >= cfg.FAILURES
            c.execute("UPDATE seat SET failures=?,online=?", (failures, s["online"] and not offline))
            if offline and s["online"]:
                log(c, t, "B 板离线")
        else:
            up = d["uptime_ms"]
            reset = (not s["online"] or up < s["uptime"] or t - s["last_sample"] > cfg.FRESH)
            if not s["online"]:
                log(c, t, "B 板上线")
            c.execute("UPDATE seat SET online=1,failures=0,actual=?", (d["indicator"],))
            if up == s["uptime"] and s["online"]:
                reconcile(c, t)
                return LIGHT[seat(c)["state"]]
            physical, candidate, streak = (None, None, 0) if reset else (
                s["physical"], s["candidate"], s["streak"])
            if d["valid"]:
                near = int(d["distance_cm"] <= cfg.THRESHOLD)
                streak = streak + 1 if candidate == near else 1
                candidate = near
                if streak >= cfg.DEBOUNCE:
                    physical = near
            if physical is not None and physical != s["physical"]:
                log(c, t, "传感器确认占用" if physical else "传感器确认空置")
            c.execute("""UPDATE seat SET last_sample=?,uptime=?,physical=?,candidate=?,
                       streak=?,valid=?""", (t, up, physical, candidate, streak, d["valid"]))
        row = seat(c)
        c.execute("""INSERT INTO seat_readings(ts,distance_cm,valid,occupied,online,uptime_ms,indicator)
                  VALUES(?,?,?,?,?,?,?)""", (t, d["distance_cm"] if d and d["valid"] else None,
                  int(bool(d and d["valid"])), row["physical"], row["online"],
                  d and d["uptime_ms"], row["actual"]))
        reconcile(c, t)
        return LIGHT[seat(c)["state"]]
