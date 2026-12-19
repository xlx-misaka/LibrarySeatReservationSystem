"""只对指定 B 板验证 GET、同色 PUT 和再次 GET。"""
import asyncio
import sys
from pathlib import Path

import aiocoap

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"server"))
import coap_poller as client


async def check():
    ctx = await aiocoap.Context.create_client_context(
        transports=["simple6" if sys.platform == "win32" else "udp6"])
    try:
        first = client.sm.validate(await client.request(ctx, "/seat"))
        print(first)
        reply = await client.request(ctx, "/indicator", first["indicator"])
        last = client.sm.validate(await client.request(ctx, "/seat"))
        assert last["indicator"] == reply["indicator"] == first["indicator"]
        print("CoAP GET/PUT/GET OK", reply)
    finally:
        await ctx.shutdown()


if __name__ == "__main__":
    asyncio.run(check())
