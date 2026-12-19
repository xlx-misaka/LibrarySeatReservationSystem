import sys
import asyncio
import json
import logging

import aiocoap as coap
import config
import db
import state_machine as sm


async def request(ctx, path, mode=None):
    msg = coap.Message(code=coap.PUT if mode else coap.GET, uri=config.COAP+path)
    if mode:
        msg.payload = json.dumps({"mode": mode}).encode()
        msg.opt.content_format = 50
    response = await asyncio.wait_for(ctx.request(msg).response, .75)
    if not response.code.is_successful():
        raise ValueError(response.code)
    return json.loads(response.payload)


async def poll(ctx):
    try:
        d = sm.validate(await request(ctx, "/seat"))
    except Exception as e:
        logging.warning("GET /seat 失败 %r", e)
        sm.sample(None)
        return
    with db.transaction() as c:
        reconnect = not sm.seat(c)["online"] or sm.seat(c)["failures"]
    desired = sm.sample(d)
    if reconnect or d["indicator"] != desired:
        try:
            reply = await request(ctx, "/indicator", desired)
            if reply["indicator"] != desired:
                raise ValueError("灯色回读不一致")
            with db.transaction() as c:
                c.execute("UPDATE seat SET actual=?", (desired,))
        except Exception as e:
            logging.warning("灯色同步失败 %r", e)
            with db.transaction() as c:
                c.execute("UPDATE seat SET actual=NULL")


async def run():
    ctx = await coap.Context.create_client_context(transports=["simple6" if sys.platform == "win32" else "udp6"])
    while True:
        t = asyncio.get_running_loop().time()
        try:
            await poll(ctx)
        except Exception:
            logging.exception("轮询异常")
        await asyncio.sleep(max(0, 1+t-asyncio.get_running_loop().time()))
