import json
import logging
import paho.mqtt.client as mqtt
import config
from state_machine import swipe


def start():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

    def connected(c, userdata, flags, rc, props):
        if rc == 0:
            c.subscribe("seats/1/swipe", qos=1)

    def message(c, userdata, msg):
        if msg.retain:
            return
        try:
            ack = swipe(json.loads(msg.payload))
            c.publish("seats/1/ack", json.dumps(ack, ensure_ascii=False), qos=1)
        except Exception:
            logging.exception("刷卡消息处理失败")

    client.on_connect = connected
    client.on_message = message
    client.connect_async(config.BROKER, config.PORT)
    client.loop_start()
    return client
