#!/bin/bash
# 单机三进程，Ctrl+C 仅关闭本脚本启动的集群。
set -eu
export SPARK_LOCAL_IP=127.0.0.1
export SPARK_HOME="$(python -c 'import os,pyspark;print(os.path.dirname(pyspark.__file__))')"
if [ -z "${JAVA_HOME:-}" ] && python -c 'import jdk4py' 2>/dev/null; then
    export JAVA_HOME="$(python -c 'import jdk4py;print(jdk4py.JAVA_HOME)')"
fi
mkdir -p data/cluster
pids=()
cleanup(){
    for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
    wait || true
}
trap cleanup EXIT
trap 'exit 0' INT TERM
run_class(){
    local name=$1
    shift
    "$SPARK_HOME/bin/spark-class" "$@" >"data/cluster/$name.log" 2>&1 &
    pids+=("$!")
}
run_class master org.apache.spark.deploy.master.Master --host 127.0.0.1 --port 7077 --webui-port 8080
for i in 1 2; do
    run_class worker$i org.apache.spark.deploy.worker.Worker --host 127.0.0.1 --port $((7100+i)) \
      --webui-port $((8080+i)) --work-dir "$PWD/data/cluster/w$i" --cores 1 --memory 1536m spark://127.0.0.1:7077
done
for i in {1..40}; do
    if python -c 'import urllib.request,json;assert json.load(urllib.request.urlopen("http://127.0.0.1:8080/json/",timeout=1))["aliveworkers"]==2' 2>/dev/null; then
        echo 'Master http://127.0.0.1:8080 已连接 2 个 Worker'
        if [ "${1:-}" = "--live" ]; then
            export PYSPARK_PYTHON="$(command -v python)" TZ=Asia/Shanghai
            shift
            spark-submit --master spark://127.0.0.1:7077 --executor-memory 1g --executor-cores 1 \
              spark/analyze_spark.py "$@"
            exit 0
        fi
        if [ "${1:-}" = "--test" ]; then
            export PYSPARK_PYTHON="$(command -v python)" TZ=Asia/Shanghai
            python spark/export_csv.py --simulate 4 --out data/standalone.csv
            spark-submit --master spark://127.0.0.1:7077 --executor-memory 1g --executor-cores 1 \
              spark/analyze_spark.py "$PWD/data/standalone.csv" --check --out "$PWD/data/standalone"
            exit 0
        fi
        wait -n
        exit 1
    fi
    sleep 1
done
echo "集群未就绪，请检查 data/cluster/*.log"
exit 1
