# 图书馆座位预约与刷卡签到系统

读者刷卡签退后，座位上还放着书包，下一位能否立即签到？本项目用两块 ESP32-C3 管理一个座位。读卡器记录谁在使用座位，超声波传感器判断座位前方是否有物体。**本人签退会结束登记，系统确认空置后才允许下一位签到。**

[项目与实机分析报告（PDF）](docs/report.pdf) · [接线与接口](docs/protocol.md) · [Spark 实验指南](spark/run_standalone_guide.md) · [答辩演示](docs/defense.pptx) · [一页拍摄单](docs/video-quick.pdf) · [详细录制指南](docs/video-guide.pdf)

## 快速启动

以下命令在 Linux 或 WSL 的项目根目录执行。推荐 Python 3.11。已有项目虚拟环境时跳过安装。以下使用 uv 创建环境，也可用 `python3.11 -m venv .venv` 替代第一行。

```bash
uv venv --python 3.11 --seed .venv
source .venv/bin/activate
python -m pip install -r server/requirements.txt
```

### 只看网页和 API

Flask 同时提供网页、静态资源和接口。以下命令使用独立的预览数据库，无需热点、开发板、MQTT 或 Java。

```bash
source .venv/bin/activate
mkdir -p data
(cd server && SEAT_DB=../data/preview.sqlite python -c 'import app; app.db.init(); app.app.run(host="127.0.0.1", port=5001)')
```

打开 [控制台](http://127.0.0.1:5001/) 或 [状态接口](http://127.0.0.1:5001/api/status)。首次打开显示离线、待核实（`VERIFY`）是正常现象。可以查看页面、提交预约和查询事件。刷卡、测距与灯控需要以下任一种设备模式。按 Ctrl+C 停止预览。

### 无硬件演示完整流程

安装其余依赖，启动模拟器。它会在本机运行 MQTT Broker（TCP 1883）和 CoAP 设备（UDP 5683）。

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/simulate_devices.py
```

在第二个终端启动服务。两个终端都要保持运行。

```bash
source .venv/bin/activate
mkdir -p data
SEAT_DB=data/virtual.sqlite python server/app.py
```

打开 [设备控制台](http://127.0.0.1:5000/)，等到在线、空置且绿灯。下表中的命令在模拟器终端逐条输入，每条按回车。改变距离后等到网页显示新状态。

| 步骤 | 操作 | 预期结果 |
| --- | --- | --- |
| 预约签到 | 网页预约卡 A，立即开始，时长 180 秒。30 秒内输入 `a` | A 登记成功，红灯 |
| 重投与争用 | 依次输入 `retry`、`b` | 重投返回相同回执，B 争用失败，A 仍在使用 |
| 暂离返回 | 输入 `sit`，确认占用后输入 `empty`，黄闪后 20 秒内再输入 `sit` | 暂离期间保留登记，返回后恢复红灯 |
| 签退与释放 | 确认占用后输入 `a`，再输入 `empty` | 先结束登记并亮紫灯，确认空置后转绿 |

更多场景见[断线重连与验收步骤](docs/protocol.md#6-联调与验收)。结束时停止两个终端中的进程。

### Windows 双板实机联调

仅适用于已按[本机联调说明](docs/protocol.md#7-本机-windows-热点联调)配置热点、固件、B 板地址识别和 Windows 虚拟环境的电脑。先停止模拟器及占用 5000 端口的服务，给两板供电。

```bash
bash scripts/windows_lab.sh start
bash scripts/windows_lab.sh status
```

脚本会开启 Windows 移动热点，等待 B 板连接，再启动 Broker 和 [控制台](http://127.0.0.1:5000/)。数据保存在 Windows 的 `%LOCALAPPDATA%\LibrarySeatLab\live.sqlite`。结束时执行 `bash scripts/windows_lab.sh stop`，再从 Windows 快捷设置关闭热点。

## 系统如何判断座位可用

```mermaid
flowchart LR
  A["A 板 · RFID"] <-->|刷卡与回执| M[MQTT Broker]
  M <--> S["Flask · 状态机"]
  B["B 板 · 超声波与指示灯"] <-->|CoAP 测距与灯控| S
  W[浏览器] <-->|HTTP| S
  S <--> D[(SQLite)]
  D -->|分轮导出 CSV| P[Spark MLlib]
  P --> R[离线实验报告]
```

| 状态 | B 板灯色 | 可执行的操作 |
| --- | --- | --- |
| FREE / RESERVED | 绿 | 空闲时可现场签到，预约生效后仅预约人可签到 |
| ACTIVE | 红 | 本人可签退，其他卡刷卡记为争用 |
| AWAY | 黄闪 | 已坐下后离开，默认保留 20 秒，返回后继续使用 |
| VERIFY | 紫 | 等待现场确认，暂停新签到 |

设备离线或数据过期时，系统暂停新签到和自动释放。网页分别显示目标灯色和设备回读。默认需要 3 次有效且一致的测距结果才能确认物理状态。具体超时和转换条件见[状态机](docs/protocol.md#4-业务状态机)。

## 实机数据与预测

2026 年 12 月 18 日的两轮实机记录共得到 21 个完整分钟。任务是根据前一分钟和当前分钟的登记率、签到次数、争用次数，预测下一分钟登记率是否达到 70%。

| 轮次 | 原始记录 | 完整分钟 | 用途 |
| --- | ---: | ---: | --- |
| lab01 | 1,027 | 15 | 13 条训练样本 |
| lab02 | 377 | 6 | 4 条测试样本 |

决策树答对 **2/4**，沿用当前类别的基线答对 **3/4**。两者都识别出唯一的高使用窗口，决策树多一次误报。样本来自同一天的单座位，无法据此推断其他日期的表现。预测仅用于离线分析，不参与座位释放。

[查看实验报告](docs/report.pdf)可直接阅读结果。原始 CSV、数据库和本机输出位于 Git 忽略的 `data/` 或 Windows 用户目录。仅克隆仓库时，可按 [Spark 指南](spark/run_standalone_guide.md)生成模拟数据，或从实机数据库导出新轮次。

### 用已有 CSV 重跑分析

需要 Java 17 和完整依赖。没有系统 Java 时，可在虚拟环境内安装 `python -m pip install jdk4py==17.0.9.2`。以下命令读取本机两轮 CSV，写入新目录，保留原分析结果。

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
raw="$PWD/data/hardware"
out="$(mktemp -d "$raw/review-XXXXXX")"
bash scripts/standalone.sh --live "$raw/lab01.csv" "$raw/lab02.csv" --minutes 1 --out "$out"
python spark/lab_report.py "$out" "$raw/lab01.csv" "$raw/lab02.csv"
echo "$out/report.html"
```

脚本会启动一个 Master 和两个 Worker，任务结束后关闭集群。生成报告时会从原始 CSV 重新计算窗口交集并核对分类结果。浏览器打开输出的 HTML 即可查看或打印为 PDF。

## 验证与维护

安装完整依赖后，从项目根目录按需运行。Spark 测试会覆盖各自输出目录中的同名结果。

| 命令 | 验证内容 |
| --- | --- |
| `python -m pytest -q` | 临时数据库中的业务规则，以及本机回环通信、重复报文与重连 |
| `bash scripts/test_spark.sh` | 默认窗口的模拟数据分析，写入 `data/result/` |
| `bash scripts/test_spark.sh 1` | 按 1 分钟分窗，写入 `data/result/` |
| `bash scripts/standalone.sh --test` | 双 Worker 模拟分析，写入 `data/standalone/` |

修改业务流程时从 [状态机](server/state_machine.py) 和 [数据库约束](server/schema.sql) 入手。网页位于 [模板](server/templates/) 和 [静态资源](server/static/)，两块板的程序位于 [firmware](firmware/)。[答辩排练稿](docs/defense.md)和[录制分镜](docs/video-script.pdf)列出了演示顺序与现场检查项。
