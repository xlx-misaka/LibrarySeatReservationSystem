import os
from pathlib import Path

DB = os.getenv("SEAT_DB", str(Path(__file__).with_name("seat.sqlite")))
BROKER = os.getenv("MQTT_HOST", "127.0.0.1")
PORT = int(os.getenv("MQTT_PORT", 1883))
WEB_HOST = os.getenv("WEB_HOST", "127.0.0.1")
WEB_PORT = int(os.getenv("WEB_PORT", 5000))
COAP = os.getenv("COAP_URL", "coap://127.0.0.1:5683").rstrip("/")
CHECKIN = int(os.getenv("CHECKIN_SECONDS", 30))
AWAY = int(os.getenv("AWAY_SECONDS", 20))
USE = int(os.getenv("USE_SECONDS", 120))
THRESHOLD = float(os.getenv("DISTANCE_CM", 50))
DEBOUNCE = int(os.getenv("DEBOUNCE", 3))
FAILURES = int(os.getenv("OFFLINE_FAILURES", 3))
FRESH = float(os.getenv("FRESH_SECONDS", 3))
if min(WEB_PORT, CHECKIN, AWAY, USE, THRESHOLD, DEBOUNCE, FAILURES, FRESH) <= 0:
    raise ValueError("配置必须为正数")
