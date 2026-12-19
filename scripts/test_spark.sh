#!/bin/bash
set -eu
export TZ=Asia/Shanghai SPARK_LOCAL_IP=127.0.0.1 OPENBLAS_NUM_THREADS=1
export PYSPARK_PYTHON="$(command -v python)"
if [ -z "${JAVA_HOME:-}" ] && python -c 'import jdk4py' 2>/dev/null; then
    export JAVA_HOME="$(python -c 'import jdk4py;print(jdk4py.JAVA_HOME)')"
fi
mkdir -p data
python spark/export_csv.py --simulate 4 --minutes "${1:-30}" --out data/test.csv
spark-submit --master 'local[2]' spark/analyze_spark.py data/test.csv --minutes "${1:-30}" --check
