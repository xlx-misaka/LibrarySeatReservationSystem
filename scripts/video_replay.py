"""验收录像用。真实 MQTT 回环通信，虚拟输入，临时数据库。"""
import asyncio
import json
import socket
import sys
import tempfile
from pathlib import Path

import simulate_devices as sim

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import config
import db
import mqtt_worker
import state_machine as sm


async def demo():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        config.BROKER, config.PORT = sock.getsockname()
    broker = await sim.broker(config.PORT)
    worker = mqtt_worker.start()
    reader = None
    try:
        loop = asyncio.get_running_loop()
        queue = asyncio.Queue()
        reader = await asyncio.to_thread(sim.reader, config.BROKER, config.PORT,
                                         lambda ack: loop.call_soon_threadsafe(queue.put_nowait, ack))
        print("独立测试  |  本机 MQTT  |  模拟空座与刷卡  |  临时 SQLite", flush=True)
        for i in range(config.DEBOUNCE):
            await asyncio.sleep(1)
            sm.sample(dict(seat_id=1, uptime_ms=(i+1)*1000, distance_cm=80,
                           indicator="green", valid=True, occupied=False))
        payload = sim.message("A001")
        event = json.loads(payload)["event_id"]
        results = []
        for title in ("首次投递", "原报文重投"):
            print(f"\n{title}   event_id = {event}", flush=True)
            reader.publish("seats/1/swipe", payload, qos=1)
            ack = await asyncio.wait_for(queue.get(), timeout=5)
            with db.transaction() as conn:
                active = conn.execute("SELECT id FROM sessions WHERE end IS NULL").fetchall()
                total = conn.execute("SELECT count(*) FROM sessions").fetchone()[0]
                count = conn.execute("SELECT count(*) FROM events WHERE event_id=?", (event,)).fetchone()[0]
            ids = [r[0] for r in active]
            print("回执", json.dumps(ack, ensure_ascii=False), flush=True)
            print(f"登记总数 {total}   有效登记数 {len(ids)}   登记 ID {ids}   相同事件号记录数 {count}", flush=True)
            if ack["event_id"] != event or not ack["ok"] or total != 1 or count != 1 or len(ids) != 1:
                raise RuntimeError("请检查回执与登记")
            results.append((ack, ids))
            await asyncio.sleep(1.5)
        if results[0] != results[1]:
            raise RuntimeError("重投前后结果不一致")
        print("\n通过  |  两次回执一致，登记 ID 未变，仅执行一次签到。")
    finally:
        for c in (reader, worker):
            if c:
                c.disconnect()
                await asyncio.to_thread(c.loop_stop)
        await broker.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        config.DB = str(Path(folder)/"replay.sqlite")
        db.init()
        asyncio.run(demo())
