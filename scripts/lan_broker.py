"""仅在指定的实验网卡和本机回环地址提供 MQTT，不启动虚拟板。"""
import argparse
import asyncio
import ipaddress

from amqtt.broker import Broker


async def serve(host, port):
    address = ipaddress.IPv4Address(host)
    if address.is_unspecified or address.is_multicast or not address.is_private:
        raise ValueError("请指定实验网络的私有 IPv4 地址")
    listeners = {"default": {"type": "tcp", "bind": f"127.0.0.1:{port}"}}
    if not address.is_loopback:
        listeners["boards"] = {"type": "tcp", "bind": f"{address}:{port}"}
    broker = Broker({"listeners": listeners, "plugins": {
        "amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}}})
    await broker.start()
    print("MQTT 已监听", [item["bind"] for item in listeners.values()], flush=True)
    try:
        await asyncio.Event().wait()
    finally:
        await broker.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("host", help="电脑在隔离实验网中的 IPv4 地址")
    parser.add_argument("--port", type=int, default=1883)
    args = parser.parse_args()
    try:
        asyncio.run(serve(args.host, args.port))
    except KeyboardInterrupt:
        pass
