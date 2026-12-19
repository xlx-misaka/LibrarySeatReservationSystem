import argparse
import json
from pyspark.sql import SparkSession, Window, functions as F
from pyspark.ml.feature import StandardScaler, VectorAssembler
from pyspark.ml.clustering import KMeans
from pyspark.ml.evaluation import ClusteringEvaluator
from pyspark.ml.classification import DecisionTreeClassifier

KEY = ["is_simulated", "round_id"]
FEATURES = ["registered", "checkins", "conflicts"]
col = F.col


def windows(df, w):
    # 先展开所有相交窗口，再裁剪区间。点事件只落在一个窗口中。
    begin = F.floor(col("start") / w).cast("long")
    last = F.greatest(begin, F.ceil(col("end") / w).cast("long") - 1)
    parts = df.withColumn("t", F.explode(F.sequence(begin, last))).withColumn("t", col("t")*w)
    seconds = F.least(col("end"), col("t")+w) - F.greatest(col("start"), col("t"))

    def total(kind, value=seconds):
        return F.sum(F.when(col("kind") == kind, value).otherwise(0)).alias(kind)

    grouped = parts.groupBy(*KEY, "t").agg(
        *(total(k) for k in ["session", "busy", "idle", "offline", "unknown", "round"]),
        total("checkin", 1).alias("checkins"), total("conflict", 1).alias("conflicts"))
    return (grouped.withColumn("registered", col("session")/w)
            .withColumn("observed", col("busy")+col("idle"))
            .withColumn("onsite", F.when(col("observed") > 0, col("busy")/col("observed")))
            .withColumn("window_start", F.from_unixtime("t")))


def metrics(rows, pred):
    matrix = [[0, 0], [0, 0]]
    for row in rows:
        matrix[int(row.label)][int(row[pred])] += 1
    high = sum(matrix[1])
    return dict(matrix=matrix, recall=matrix[1][1]/high if high else None,
                accuracy=(matrix[0][0]+matrix[1][1])/len(rows))


def analyze(spark, src, out, minutes, check=False):
    raw = spark.read.schema("round_id string,is_simulated int,kind string,start double,end double").csv(
        src, header=True, mode="FAILFAST")
    # 同一来源的轮次不可重叠，避免重复快照泄漏到测试集。
    bounds = raw.filter(col("kind") == "round").orderBy("is_simulated", "start").collect()
    seen, ends = set(), {}
    for row in bounds:
        key = (row.is_simulated, row.round_id)
        if key in seen or row.start < ends.get(row.is_simulated, row.start) or row.start >= row.end:
            raise ValueError(f"实验轮次重复、范围重叠或起止时间错误 {key}")
        ends[row.is_simulated] = row.end
        seen.add(key)
    w = minutes*60
    data = windows(raw, w).cache()
    data.orderBy(*KEY, "t").coalesce(1).write.mode("overwrite").csv(out+"/windows", header=True)
    if check:
        first = data.filter("round_id='sim000' AND is_simulated=1").orderBy("t").take(2)
        assert [x.session for x in first] == [w/3, w/2]
        assert [x.registered for x in first] == [1/3, .5]
        assert all(x.onsite == .5 and x.offline == w/5 for x in first)
    # 仅对完整窗口建模，按来源独立训练。
    for sim in [0, 1]:
        full = data.filter((col("is_simulated") == sim) & (col("round") == w))
        if not full.take(1):
            continue
        report = {"is_simulated": sim, "features": FEATURES}
        vectors = VectorAssembler(inputCols=FEATURES, outputCol="raw").transform(full)
        if vectors.select(*FEATURES).distinct().limit(3).count() >= 3:
            scaler = StandardScaler(inputCol="raw", outputCol="features", withMean=True).fit(vectors)
            scaled = scaler.transform(vectors).cache()
            model = KMeans(k=3, seed=42).fit(scaled)
            clusters = model.transform(scaled)
            counts = {x.prediction: x["count"] for x in clusters.groupBy("prediction").count().collect()}
            report["clusters"] = [dict(id=i, n=counts.get(i, 0), standardized=v.tolist(),
                center=(v*scaler.std.toArray()+scaler.mean.toArray()).tolist())
                for i, v in enumerate(model.clusterCenters())]
            report["silhouette"] = ClusteringEvaluator().evaluate(clusters)
            scaled.unpersist()
        else:
            report["kmeans"] = "不同特征不足三组"
        order = Window.partitionBy(*KEY).orderBy("t")
        seq = full.withColumn("next_rate", F.lead("registered").over(order))
        previous = []
        for f in FEATURES:
            previous.append("prev_"+f)
            seq = seq.withColumn(previous[-1], F.lag(f).over(order))
        seq = (seq.filter(col("next_rate").isNotNull() & col(previous[0]).isNotNull())
               .withColumn("label", (col("next_rate") >= .7).cast("double"))
               .withColumn("baseline", (col("registered") >= .7).cast("double")))
        examples = VectorAssembler(inputCols=FEATURES+previous, outputCol="features").transform(seq).cache()
        rounds = [r.round_id for r in examples.groupBy("round_id").agg(
            F.min("t").alias("first")).orderBy("first", "round_id").collect()]
        if len(rounds) >= 2:
            train = examples.filter(col("round_id") != rounds[-1])
            test = examples.filter(col("round_id") == rounds[-1])
            tree = DecisionTreeClassifier(maxDepth=4, seed=42).fit(train)
            scored = (tree.transform(test).withColumn("target_start", F.from_unixtime(col("t")+w))
                      .select("round_id", "window_start", "target_start", *FEATURES, *previous,
                              "next_rate", "label", "prediction", "baseline")
                      .orderBy("window_start").cache())
            scored.coalesce(1).write.mode("overwrite").csv(out+f"/predictions_{sim}", header=True)
            predictions = scored.select("label", "prediction", "baseline").collect()
            report.update(train_samples=train.count(), test_samples=len(predictions),
                          threshold=0.7, window_minutes=minutes)
            scored.unpersist()
            report.update(train=rounds[:-1], test=rounds[-1], inputs=FEATURES+previous,
                          rules=tree.toDebugString, tree=metrics(predictions, "prediction"),
                          baseline=metrics(predictions, "baseline"))
        else:
            report["tree"] = "需要至少两轮，每轮至少三个完整窗口"
        examples.unpersist()
        if check and sim:
            assert len(report["clusters"]) == 3 and "matrix" in report["tree"]
        result = json.dumps(report, ensure_ascii=False, indent=2)
        print(result)
        spark.createDataFrame([(result,)], ["value"]).coalesce(1).write.mode("overwrite").text(
            out+f"/report_{sim}")
    data.unpersist()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("csv", nargs="+")
    p.add_argument("--minutes", type=int, default=30)
    p.add_argument("--out", default="data/result")
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    if a.minutes <= 0:
        p.error("窗口分钟数须为正")
    ss = (SparkSession.builder.appName("LibrarySeat").config("spark.sql.shuffle.partitions", 4)
          .config("spark.sql.session.timeZone", "Asia/Shanghai").getOrCreate())
    ss.sparkContext.setLogLevel("ERROR")
    try:
        analyze(ss, a.csv, a.out, a.minutes, a.check)
    finally:
        ss.stop()
