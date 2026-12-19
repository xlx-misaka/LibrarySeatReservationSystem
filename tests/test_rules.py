from concurrent.futures import ThreadPoolExecutor
import csv
import time

import pytest
import config
import db
import state_machine as sm
from app import app
from export_csv import export


def read(t, cm=100):
    return sm.sample(dict(seat_id=1, distance_cm=cm, occupied=bool(cm and cm <= 50),
                          valid=cm is not None, uptime_ms=t*1000, indicator="green"), t)


def series(t, cm=100):
    for i in range(3):
        result = read(t+i, cm)
    return result


def swipe(event, t, card="A001"):
    return sm.swipe(dict(event_id=event, seat_id=1, card_uid=card, ts=t), t)


def test_reservation_contention_and_retry():
    series(0)
    sm.reserve("A001", 3, 100, 2)
    assert swipe("early", 3, "B002")["reason"] == "争用"
    ack = swipe("a", 3)
    assert ack["color"] == "green"
    assert swipe("b", 3, "B002")["color"] == "red"
    assert swipe("a", 4) == ack
    with db.transaction() as c:
        assert sm.active(c)["card_uid"] == "A001"
        assert c.execute("SELECT count(*) FROM sessions").fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM events WHERE reason='争用'").fetchone()[0] == 2


def test_concurrency():
    series(0)

    def book(i):
        try:
            sm.reserve("A001", 10+i, 100, 2)
            return 1
        except ValueError:
            return 0

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(book, range(8))) == 1
        assert all(x["ok"] for x in pool.map(lambda _: swipe("same", 3), range(8)))
    with db.transaction() as c:
        assert sm.active(c)["deadline"] <= 17
        assert c.execute("SELECT count(*) FROM events WHERE event_id='same'").fetchone()[0] == 1


def test_return_checkout_object():
    series(0)
    swipe("start", 2)
    assert series(3, 20) == "red"
    assert series(6) == "yellow_blink"
    assert series(9, 20) == "red"
    with db.transaction() as c:
        assert sm.active(c)["away_since"] is None
    assert swipe("end", 12)["color"] == "blue"
    assert swipe("blocked", 12, "B002")["reason"] == "待核实"
    assert read(13) == read(13) == read(14, None) == read(15) == "purple_verify"
    assert read(16) == "green"


@pytest.mark.parametrize("kind", ["reservation", "away", "use"])
def test_offline_protection(kind):
    series(0)
    if kind == "reservation":
        sm.reserve("A001", 2, 80, 2)
    else:
        swipe("start", 2)
        if kind == "away":
            series(3, 25)
            series(6)
    for t in range(9, 12):
        sm.sample(None, t)
    assert sm.sample(None, 130) == "purple_verify"
    with db.transaction() as c:
        assert not sm.seat(c)["online"]
        assert sm.pending(c, 130) if kind == "reservation" else sm.active(c)
    assert read(131) == read(132) == "purple_verify"
    assert read(133) == "green"
    with db.transaction() as c:
        assert not sm.active(c) and not sm.pending(c, 133)


def test_use_deadline_object():
    series(0)
    swipe("start", 2)
    assert series(120, 25) == "purple_verify"
    assert series(123) == "green"


def test_api():
    web = app.test_client()
    assert web.get("/").status_code == 200
    assert web.post("/api/cards", json={"a":"aabb","b":"ccdd"}).status_code == 200
    assert web.get("/api/status").json["a"] == "AABB"
    t = time.time()
    r = dict(card_uid="AABB", start=t, end=t+60)
    assert web.post("/api/reservations", json=r).status_code == 201
    assert web.post("/api/reservations", json=r).status_code == 400
    assert web.get("/api/events?q=预约").json[0]["card_uid"] == "AABB"


def test_export(tmp_path):
    series(0)
    swipe("a", 2)
    read(3, None)
    for i in range(4, 7):
        sm.sample(None, i)
    path = tmp_path/"test.csv"
    export(path, config.DB, 1, until=10)
    with path.open() as f:
        rows = list(csv.DictReader(f))
    real = [r for r in rows if r["is_simulated"] == "0"]
    assert any(r["kind"] == "offline" and float(r["start"]) == 6 for r in real)
    assert any(r["kind"] == "session" and float(r["end"]) == 10 for r in real)
    assert all(r["is_simulated"] == "1" for r in rows if r["round_id"] == "sim000")


def test_invalid_does_not_flip_or_release():
    assert series(0) == "green"
    assert read(3, None) == "green"
    assert read(4, 25) == "green"
    assert read(5, 25) == "green"
    assert read(6, 25) == "purple_verify"
    assert series(7) == "green"
    swipe("in", 9)
    assert read(10, None) == "red"
    assert swipe("out", 10)["state"] == "VERIFY"
    assert read(11) == "green"


def test_away_timeout_with_object_and_recovery():
    series(0)
    swipe("in", 2)
    series(3, 15)
    series(6)
    for t in range(9, 27):
        assert read(t) == "yellow_blink"
    assert read(27, 25) == "yellow_blink"
    assert read(28, 25) == read(29, 25) == "purple_verify"
    with db.transaction() as c:
        assert sm.active(c)
    assert series(30) == "green"
    with db.transaction() as c:
        assert not sm.active(c)


def test_round_slice(tmp_path):
    series(0)
    swipe("open", 2)
    swipe("other", 3, "B002")
    read(3, 90)
    read(4, 90)
    swipe("other2", 5, "B002")
    swipe("close", 6)
    target = tmp_path/"cut.csv"
    export(target, config.DB, name="lab02", since=3, until=5)
    with target.open() as f:
        rows = list(csv.DictReader(f))
    assert all(r["round_id"] == "lab02" and r["is_simulated"] == "0" for r in rows)
    assert all(3 <= float(r["start"]) <= float(r["end"]) <= 5 for r in rows)
    assert [r["kind"] for r in rows].count("conflict") == 1
    assert not any(r["kind"] == "checkin" for r in rows)
    for kind in ("round", "session"):
        row, = [r for r in rows if r["kind"] == kind]
        assert float(row["start"]) == 3 and float(row["end"]) == 5
    assert sum(float(r["end"])-float(r["start"]) for r in rows if r["kind"] == "idle") == 2
    with pytest.raises(ValueError):
        export(target, config.DB, since=8, until=8)
