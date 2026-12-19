"""虚拟 A/B 板，默认在本机提供独立测试 Broker。"""
import argparse
from collections import deque
import asyncio
import json
import time
import uuid
from urllib.request import urlopen

import aiocoap as coap
import aiocoap.resource as resource
import paho.mqtt.client as mqtt
from amqtt.broker import Broker


def response(data, code=coap.CONTENT):
    return coap.Message(code=code, payload=json.dumps(data).encode(), content_format=50)


class Board(resource.Resource):
    def __init__(self):
        super().__init__()
        self.distance = 100
        self.mode = "purple_verify"
        self.ctx = None
        self.boot = time.monotonic()
        self.calls = deque(maxlen=100)

    async def render_get(self, request):
        self.calls.append("GET")
        return response(dict(seat_id=1, distance_cm=self.distance, valid=self.distance is not None,
                             occupied=self.distance is not None and self.distance <= 50,
                             uptime_ms=int(time.monotonic()-self.boot)*1000, indicator=self.mode))

    async def render_put(self, request):
        mode = json.loads(request.payload).get("mode")
        if mode not in ("green", "red", "yellow_blink", "purple_verify"):
            return response({}, coap.BAD_REQUEST)
        self.mode = mode
        self.calls.append("PUT "+mode)
        print("B 板灯色", mode, flush=True)
        return response(dict(indicator=mode), coap.CHANGED)

    async def online(self, enabled, port=5683):
        if enabled and not self.ctx:
            root = resource.Site()
            root.add_resource(["seat"], Seat(self))
            root.add_resource(["indicator"], Indicator(self))
            self.ctx = await coap.Context.create_server_context(
                root, bind=("127.0.0.1", port), transports=["udp6"])
        elif not enabled and self.ctx:
            await self.ctx.shutdown()
            self.ctx = None


class Seat(resource.Resource):
    def __init__(self, board):
        super().__init__()
        self.render_get = board.render_get


class Indicator(resource.Resource):
    def __init__(self, board):
        super().__init__()
        self.render_put = board.render_put


async def broker(port):
    b = Broker({"listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{port}"}},
                "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}}})
    await b.start()
    return b


def reader(host, port, callback):
    a = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    a.on_connect = lambda c, u, flags, rc, props: c.subscribe("seats/1/ack", qos=1)
    a.on_message = lambda c, u, msg: callback(json.loads(msg.payload))
    a.connect(host, port)
    a.loop_start()
    return a


def message(card):
    return json.dumps(dict(event_id=uuid.uuid4().hex, card_uid=card, seat_id=1, ts=int(time.monotonic()*1000)))


async def main(host):
    b = None if host else await broker(1883)
    board = Board()
    await board.online(True)
    a = reader(host or "127.0.0.1", 1883, print)
    last = None
    print("a/b 刷卡 | retry 重投 | sit 坐下 | empty 空置 | invalid 无回波 | off/on 断网/恢复 | q 退出")
    try:
        while True:
            cmd = (await asyncio.to_thread(input, "> ")).strip().lower()
            if cmd == "q":
                break
            if cmd in ("a", "b"):
                try:
                    with urlopen("http://127.0.0.1:5000/api/status", timeout=2) as r:
                        last = message(json.load(r)[cmd])
                except OSError:
                    print("请先启动 app.py")
                    continue
            if cmd in ("a", "b", "retry") and last:
                a.publish("seats/1/swipe", last, qos=1)
            elif cmd in ("off", "on"):
                await board.online(cmd == "on")
            elif cmd in ("sit", "empty", "invalid"):
                board.distance = dict(sit=25, empty=100, invalid=None)[cmd]
    finally:
        a.disconnect()
        a.loop_stop()
        await board.online(False)
        if b:
            await b.shutdown()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--broker", help="使用已有 Broker，指定主机地址")
    try:
        asyncio.run(main(p.parse_args().broker))
    except (KeyboardInterrupt, EOFError):
        pass
