import asyncio
import socket
import time

import aiocoap
import config
import db
import coap_poller
import mqtt_worker
import simulate_devices as sim
import state_machine as sm


def port(kind):
    with socket.socket(type=kind) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_wire(monkeypatch):
    tcp, udp = port(socket.SOCK_STREAM), port(socket.SOCK_DGRAM)
    monkeypatch.setattr(config, "PORT", tcp)
    monkeypatch.setattr(config, "BROKER", "127.0.0.1")
    monkeypatch.setattr(config, "COAP", f"coap://127.0.0.1:{udp}")
    asyncio.run(exercise(tcp, udp))


async def exercise(tcp, udp):
    broker = await sim.broker(tcp)
    board = sim.Board()
    await board.online(True, udp)
    ctx = await aiocoap.Context.create_client_context(transports=["udp6"])
    worker = mqtt_worker.start()
    acks = []
    reader = await asyncio.to_thread(sim.reader, "127.0.0.1", tcp, acks.append)
    try:
        for i in range(3):
            await coap_poller.poll(ctx)
            await asyncio.sleep(1.02)
        assert board.mode == "green"
        t = time.time()
        sm.reserve("A001", t, t+60)
        msg = sim.message("A001")
        for i, payload in enumerate([msg, msg, sim.message("B002")]):
            reader.publish("seats/1/swipe", payload, qos=1)
            for _ in range(40):
                await asyncio.sleep(.05)
                if len(acks) > i:
                    break
        assert acks[0] == acks[1] and acks[2]["reason"] == "争用"
        await coap_poller.poll(ctx)
        assert board.mode == "red"
        await board.online(False)
        for _ in range(3):
            await coap_poller.poll(ctx)
        with db.transaction() as c:
            assert sm.active(c) and not sm.seat(c)["online"]
        board.mode = "green"
        board.calls.clear()
        await board.online(True, udp)
        await coap_poller.poll(ctx)
        assert list(board.calls) == ["GET", "PUT red"]
        with db.transaction() as c:
            assert board.mode == sm.seat(c)["actual"] == "red"
    finally:
        for client in (reader, worker):
            client.disconnect()
            await asyncio.to_thread(client.loop_stop)
        await ctx.shutdown()
        await board.online(False)
        await broker.shutdown()
