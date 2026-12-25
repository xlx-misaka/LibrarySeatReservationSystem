# Spark Standalone 实验

在仓库根目录按 [README](../README.md) 安装 Python 3.11、PySpark 3.5.5 和 Java 17。以下为 Linux 单机三个独立进程，共用同一文件系统。若机器已有集群，请避开 7077、7101、7102、8080–8082 端口。启动前激活虚拟环境。

完成双轮真机分析后，可通过 `python spark/lab_report.py` 在本机生成可打印的 A4 实验报告（见[生成双轮真机报告](#生成双轮真机报告)）。已有两轮 CSV 时可直接按 [README](../README.md#用已有-csv-重跑分析) 重跑。以下示例中的 `--out` 会覆盖同名输出，复现实验请使用新目录。

## 1. Master 和两个 Worker

```bash
source .venv/bin/activate
bash scripts/standalone.sh
```

脚本用 spark-class 启动 Master，每个 Worker 分配 1 核、1536 MiB。等到日志显示两个 Worker 连入，保持终端打开。另一个终端运行下方命令。也可直接用 `bash scripts/standalone.sh --test` 跑完四轮补充实验后自动退出。

```bash
source .venv/bin/activate
export TZ=Asia/Shanghai SPARK_LOCAL_IP=127.0.0.1
export PYSPARK_PYTHON="$(command -v python)"
# 使用 jdk4py 时设置，系统已有 Java 17 时可略过
if python -c 'import jdk4py' 2>/dev/null; then
  export JAVA_HOME="$(python -c 'import jdk4py;print(jdk4py.JAVA_HOME)')"
fi
python spark/export_csv.py --simulate 4 --out data/example.csv
spark-submit --master spark://127.0.0.1:7077 --executor-cores 1 --executor-memory 1g \
  spark/analyze_spark.py "$PWD/data/example.csv" --minutes 30 --check --out "$PWD/data/demo"
cat data/demo/windows/part* | head -3
cat data/demo/report_1/part*
```

## 2. 截图顺序

1. 打开 [Master](http://127.0.0.1:8080)，截取 URL、两个 ALIVE Worker、各自核数和内存。两个 Worker UI 分别在 8081、8082。
2. 提交前准备 [应用 UI](http://127.0.0.1:4040)，运行期间刷新。截取 Master 的 Running Applications 和应用 Executors 页，确认有两个不同的 executor ID，分别查看完成的任务数。4040 被占用时看提交日志中的端口。
3. 截取 Jobs、Stages 或 SQL 页的并行任务与执行时间。任务结束后应用 UI 会关闭，可重复提交，Master 仍列出 Completed Applications。最后截取下方窗口 CSV 与模型报告并标明数据来源。
4. 在第一个终端按 Ctrl+C 关闭这三个进程。日志在 data/cluster 下。如跨机器部署，需给 Master 设置可达的主机地址、统一 Python 环境，并将输入输出改为集群共享路径。

## 3. 真机与课堂模式

每轮启动服务时用独立的 SEAT_DB 路径。按时间顺序做多轮，避免把同一个库的累积快照作为不同轮次。真机每轮建议至少运行 6 分钟，制造不同的空闲、签到和争用情形。仅供分析时，可在停服前导出，以导出时刻截断仍在进行的登记。

```bash
python spark/export_csv.py --db data/run01.sqlite --round run01 --out data/r1.csv
python spark/export_csv.py --db data/run02.sqlite --round run02 --out data/r2.csv
spark-submit --master spark://127.0.0.1:7077 --executor-cores 1 --executor-memory 1g \
  spark/analyze_spark.py "$PWD/data/r1.csv" "$PWD/data/r2.csv" --minutes 1 --out "$PWD/data/live"
```

虚拟板数据库导出时加 `--virtual`。真机为 is_simulated=0，虚拟板和 --simulate N 生成的补充轮次为 1，按来源分开建模。补充实验每轮 12 个窗口，默认 30 分钟，生成 1 分钟样例时导出和分析都传 --minutes 1。--check 专门检查带 sim000 的补充数据，真机分析请省略。--out 下的同名结果目录会被覆盖，分批实验使用不同的路径。

## 4. 手算与结果解释

CSV 列为 round_id、is_simulated、kind、start、end。起止时间为 Unix 秒，区间左闭右开。round 表示实验范围，session 表示登记，checkin/conflict 为零长度点事件，busy/idle/unknown/offline 为占用、空置、无有效判定、离线区间。有效样本沿用到下一次采样，超过 1.5 秒的间隔只计前一秒，余下视为采集中断并归入 offline。连续失败判离线前的失败读数归 unknown。现场分母不含两者。

Spark 展开每条记录涉及的窗口，再按交集秒数求和。窗口以 Unix 时间整倍数对齐，显示为上海时间。windows/part*.csv 中 round 为实验覆盖秒数，session 为登记秒数，registered=session/窗口秒数，observed=busy+idle，onsite=busy/observed，零有效观测时留空。首尾不足整窗的记录保留在明细中，训练时剔除。窗口示例为 sim000 的第一笔 09:20–09:45 登记。

| 窗口 | 登记秒 | 登记占用率 | 占用秒 | 有效秒 | 离线秒 | 现场占用率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 09:00–09:30 | 600 | 33.33% | 720 | 1440 | 360 | 50% |
| 09:30–10:00 | 900 | 50% | 720 | 1440 | 360 | 50% |

report_0/part*和 report_1/part* 分别为真机和模拟 JSON。K-Means 在标准化的登记占用率、签到次数、争用次数上聚三类。center 为还原到原单位的中心，standardized 为标准化中心，n 为样本数，silhouette 用平方欧氏距离。不同特征不足三组时提示样本不足。

决策树独立使用当前与前一窗口的三个原始特征，按 inputs 顺序解释规则编号，标签为下一窗口登记占用率 ≥ 0.7。lag/lead 在轮内计算，首尾无前序或标签的样本丢弃。至少两轮各有三个连续完整窗口，最后一轮测试，先前轮次训练。matrix 按真实类别为行、预测为列，顺序均为低、高。recall 为 TP/(TP+FN)，缺少正例时为 null。baseline 用当前是否达标预测下一窗。示例四轮使用重复的受控负载，指标只用于验证计算流程，不能据此推断真实预测效果。

## 5. 本机双 Worker 一次性运行真机数据

从根目录执行。此命令使用已有的导出文件，跑完自动关闭本次启动的三个 Spark 进程。请先关闭手动启动的同端口集群。

```bash
source .venv/bin/activate
bash scripts/standalone.sh --live "$PWD/data/hardware/lab01.csv" --minutes 1 --out "$PWD/data/hardware/analysis01"
```

第二轮应使用独立实验范围。已有服务持续写入同一数据库时，不能将全库再次导出后当作第二轮与第一轮合并，否则重复窗口将进入测试集。

### 连续采集时按实验时间划分

同一台服务器不必清库。每轮开始和结束时记下控制台时间，转换为 Unix 秒后用 --since 和 --until 裁剪真实数据。左端点包含，右端点排除。跨界登记与采样只保留交集，一次签到只落入一轮。在轮次结束后执行导出。如下例的数据库位置对应 Windows 联调环境。

```powershell
$lab = Join-Path $env:LOCALAPPDATA "LibrarySeatLab"
& "$lab\venv\Scripts\python.exe" .\spark\export_csv.py --db "$lab\live.sqlite" --since 1797601740 --until 1797602100 --round lab02 --out data\hardware\lab02.csv
```

回到 WSL 项目根目录提交任务。下例将结果写入新目录，保留原报告。

```bash
source .venv/bin/activate
out="$(mktemp -d "$PWD/data/hardware/review-XXXXXX")"
bash scripts/standalone.sh --live "$PWD/data/hardware/lab01.csv" "$PWD/data/hardware/lab02.csv" --minutes 1 --out "$out"
```

同一来源的 round 区间重叠、编号重复时分析会拒绝运行。predictions_0 中 window_start 为当前窗口，target_start 为预测窗口，next_rate 为事后核对用的实际登记率，模型输入只包含当前和上一窗口的三项特征。label、prediction、baseline 分别为实际标签、决策树结果和基线结果。

### 生成双轮真机报告

在仓库根目录激活项目虚拟环境，完成上述 --live 分析后在同一终端执行以下命令。

```bash
python spark/lab_report.py "$out" data/hardware/lab01.csv data/hardware/lab02.csv
echo "$out/report.html"
```

打开终端打印的 report.html，浏览器打印时选择 A4、开启背景图形并关闭页眉页脚。报告只接受真机数据，按输入顺序检查轮次时间，并独立复核分窗结果和分类指标。混淆矩阵中的高使用正例只统计具有完整历史的预测目标。第一轮 15 个完整窗口生成 13 条训练样本，第二轮 6 个完整窗口生成 4 条测试样本。
