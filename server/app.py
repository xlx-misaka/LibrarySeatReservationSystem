import asyncio
import threading
import time
from flask import Flask, jsonify, render_template, request
import config
import db
import state_machine as sm
import mqtt_worker
import coap_poller

app = Flask(__name__)


@app.errorhandler(ValueError)
def invalid(exc):
    return jsonify(error=str(exc)), 400


def body():
    payload = request.get_json()
    if not isinstance(payload, dict):
        raise ValueError("需要 JSON 对象")
    return payload


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/api/reservations")
def reserve():
    data = body()
    sm.reserve(data.get("card_uid"), data.get("start"), data.get("end"))
    return jsonify(ok=True), 201


@app.post("/api/cards")
def cards():
    data = body()
    a, b = sm.uid(data.get("a")), sm.uid(data.get("b"))
    if a == b:
        raise ValueError("两张卡不能相同")
    with db.transaction() as c:
        c.execute("UPDATE seat SET a=?,b=?", (a, b))
    return jsonify(ok=True)


@app.get("/api/status")
def status():
    with db.transaction() as c:
        t = time.time()
        sm.reconcile(c, t)
        s = dict(sm.seat(c))
        a = sm.active(c)
        d = c.execute("SELECT * FROM seat_readings ORDER BY id DESC LIMIT 1").fetchone()
        rs = c.execute("SELECT * FROM reservations WHERE status='pending' ORDER BY start LIMIT 20")
        return jsonify(**s, now=t, desired=sm.LIGHT[s["state"]], fresh=bool(sm.fresh(s, t)),
                       session=dict(a) if a else None, expires=sm.timeout(a) if a else None,
                       reading=dict(d) if d else None, checkin=config.CHECKIN,
                       reservations=[dict(r) for r in rs])


@app.get("/api/events")
def events():
    term = request.args.get("q", "")
    with db.transaction() as c:
        return jsonify([dict(r) for r in c.execute("""SELECT * FROM events
            WHERE reason LIKE ? OR card_uid LIKE ? OR event_id LIKE ?
            ORDER BY id DESC LIMIT 100""", ("%"+term+"%",)*3)])


if __name__ == "__main__":
    db.init()
    with db.transaction() as c:
        c.execute("UPDATE seat SET online=0, actual=NULL")
    client = mqtt_worker.start()
    threading.Thread(target=asyncio.run, args=(coap_poller.run(),), daemon=True).start()
    app.run(host=config.WEB_HOST, port=config.WEB_PORT, use_reloader=False)
