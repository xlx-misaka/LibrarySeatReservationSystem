# 图书馆座位预约与刷卡签到系统

单座位课程演示工程。A 板通过 MQTT 上报刷卡，B 板通过 CoAP 提供测距与灯控，Flask 与 SQLite 负责分配、签到、保留和释放。Spark MLlib 按轮次做离线分析。

- [接线、接口、状态机与验收步骤](docs/protocol.md)
- [Spark 单机双 Worker、数据导出与截图](spark/run_standalone_guide.md)

从仓库根目录运行，推荐 Python 3.11 和 Java 17。下列命令使用 uv，已有 Python 3.11 也可用 `python3.11 -m venv .venv` 与 `python -m pip install -r requirements.txt`。

```bash
uv venv --python 3.11
source .venv/bin/activate
uv pip install -r requirements.txt
# 若系统没有 Java 17，可在本地测试环境加装
uv pip install jdk4py==17.0.9.2
python scripts/simulate_devices.py
```

另一终端执行以下命令，打开 [演示控制台](http://127.0.0.1:5000)。等待绿灯，预约 A 后在模拟器依次输入 `a`、`retry`、`b`，每次回车，检查网页事件和终端回执。

```bash
source .venv/bin/activate
mkdir -p data
SEAT_DB=data/virtual.sqlite python server/app.py
```

已烧录的 Windows 热点双板环境见 [本机联调步骤](docs/protocol.md#7-本机-windows-热点联调)，无需再启动模拟器。

## 自动验收

```bash
source .venv/bin/activate
python -m compileall -q server scripts spark tests
pytest -q
bash scripts/test_spark.sh
bash scripts/test_spark.sh 1
bash scripts/standalone.sh --test
```

pytest 会在临时数据库和回环端口运行，Spark 验收会覆盖 data/result 或 data/standalone 中的同名结果。单独部署后台只需安装 server/requirements.txt 并使用已有的 MQTT Broker。固件使用 PlatformIO，安装和烧录见接线文档。
