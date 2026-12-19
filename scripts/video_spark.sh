#!/bin/bash
# 录像专用，保留以前的实验结果。
set -eu
cd "$(dirname "$0")/.."
source .venv/bin/activate
export TZ=Asia/Shanghai
mkdir -p data
run=$(mktemp -d "$PWD/data/film-XXXXXX")
echo "本次结果目录 $run"
python spark/export_csv.py --simulate 4 --minutes 30 --out "$run/example.csv"
python - "$run/example.csv" <<'PY'
import csv,sys,datetime
with open(sys.argv[1]) as f:
    r=next(x for x in csv.DictReader(f) if x["kind"]=="session")
    print("补充样例 is_simulated="+r["is_simulated"],r["round_id"],
          *(datetime.datetime.fromtimestamp(float(r[k])).strftime("%H:%M") for k in ["start","end"]))
PY
echo "1 Master + 2 Worker   |   Spark UI  http://127.0.0.1:4040   |   Master  http://127.0.0.1:8080"
bash scripts/standalone.sh --live "$run/example.csv" --minutes 30 --check --out "$run/result" >"$run/spark.log" 2>&1 &
job=$!
trap 'kill -TERM "$job" 2>/dev/null || true' INT TERM
if ! wait "$job"; then tail -25 "$run/spark.log"; exit 1; fi
grep -E '已连接 2 个 Worker|Executor updated: .*RUNNING' "$run/spark.log" || true
python - "$run/result" <<'PY'
import csv, json, sys
from pathlib import Path
root=Path(sys.argv[1])
with next((root/"windows").glob("part-*.csv")).open() as f:
    rows=list(csv.DictReader(f))
print("\n补充实验  |  is_simulated=1  |  每窗 1800 秒")
for r in rows[:2]:
    print(f"{r['window_start'][11:16]}  登记 {float(r['session']):.0f} 秒 / 1800 = {float(r['registered']):.2%}    "
          f"现场 {float(r['busy']):.0f} / {float(r['observed']):.0f} = {float(r['onsite']):.2%}    离线 {float(r['offline']):.0f} 秒")
m=json.loads(next((root/"report_1").glob("part-*")).read_text())
print("\n簇   窗口数   登记率中心   平均签到   平均争用")
for c in m["clusters"]:
    a,b,d=c["center"]
    print(f'{c["id"]}    {c["n"]:3}       {a:6.2%}       {abs(b):.2f}      {abs(d):.2f}')
print(f"轮廓系数 {m['silhouette']:.4f}   训练 {m['train']}   测试 {m['test']}")
for name,key in [("决策树","tree"),("基线","baseline")]:
    x=m[key]
    print(f"{name}   混淆矩阵 {x['matrix']}   召回率 {x['recall']:.0%}   准确率 {x['accuracy']:.0%}")
print("分窗核对通过。完整任务记录见",root.parent/"spark.log")
PY
