"""从真实分窗结果生成离线 HTML，独立核对时间交集和测试集评分。"""
import argparse
import csv
import json
import math
from pathlib import Path

from jinja2 import Environment, FileSystemLoader


def rows(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def part(root, subdir):
    file, = (root / subdir).glob("part-*")
    return file


def close(a, b):
    if not math.isclose(a, b, abs_tol=1e-5):
        raise ValueError(f"核对失败 {a} 与 {b}")


def verify_window(row, raw, width):
    begin, end = row["t"], row["t"] + width
    totals = {k: 0.0 for k in ("round", "session", "idle", "busy", "offline", "unknown")}
    totals.update(checkins=0, conflicts=0)
    for kind, start, stop in raw:
        if kind in ("checkin", "conflict"):
            totals[kind+"s"] += int(begin <= start < end)
        else:
            totals[kind] += max(0, min(stop, end) - max(start, begin))
    for key, value in totals.items():
        close(value, row[key])
    close(row["session"]/width, row["registered"])
    close(row["idle"] + row["busy"], row["observed"])
    close(row["observed"] + row["unknown"] + row["offline"], row["round"])
    if row["observed"]:
        close(row["busy"]/row["observed"], row["onsite"])
    elif row["onsite"] is not None:
        raise ValueError("无观测窗口应留空")


def build(root, inputs):
    report = json.loads(part(root, "report_0").read_text(encoding="utf-8"))
    width = report["window_minutes"]*60
    groups, index = [], {}
    end = 0
    for src in inputs:
        raw = rows(src)
        rid, = {r["round_id"] for r in raw}
        if any(r["is_simulated"] != "0" for r in raw):
            raise ValueError("真机报告中不能混入补充数据")
        intervals = [(r["kind"], float(r["start"]), float(r["end"])) for r in raw]
        (_, start, stop), = [r for r in intervals if r[0] == "round"]
        if start < end or stop <= start:
            raise ValueError("请按时间顺序传入独立轮次")
        end = stop
        windows = []
        for row in rows(part(root, "windows")):
            if row["is_simulated"] != "0" or row["round_id"] != rid:
                continue
            w = {key: float(v) if v else None for key, v in row.items()
                 if key not in ("round_id", "window_start")}
            w["time"] = row["window_start"]
            verify_window(w, intervals, width)
            index[rid, w["time"]] = w
            windows.append(w)
        sums = {k: sum(w[k] for w in windows) for k in
                ("checkins", "conflicts", "session", "busy", "observed", "offline", "round", "unknown")}
        close(sums["round"], stop-start)
        groups.append(dict(id=rid, windows=windows, total=sums,
                           full=sum(w["round"] == width for w in windows)))
    predictions = rows(part(root, "predictions_0"))
    close(len(predictions), report["test_samples"])
    close(sum(g["full"] for g in groups), sum(c["n"] for c in report["clusters"]))
    for model, key in [("tree", "prediction"), ("baseline", "baseline")]:
        cm = [[0, 0], [0, 0]]
        for r in predictions:
            if r["round_id"] != report["test"]:
                raise ValueError("测试轮次错误")
            source = index[r["round_id"], r["window_start"]]
            target = index[r["round_id"], r["target_start"]]
            close(target["t"]-source["t"], width)
            close(target["registered"], float(r["next_rate"]))
            actual = int(target["registered"] >= report["threshold"])
            close(actual, float(r["label"]))
            close(int(source["registered"] >= report["threshold"]), float(r["baseline"]))
            cm[actual][int(float(r[key]))] += 1
        if cm != report[model]["matrix"]:
            raise ValueError("混淆矩阵错误")
        close((cm[0][0]+cm[1][1])/len(predictions), report[model]["accuracy"])
        if sum(cm[1]):
            close(cm[1][1]/sum(cm[1]), report[model]["recall"])
        elif report[model]["recall"] is not None:
            raise ValueError("无正例时召回率应为空")
    env = Environment(loader=FileSystemLoader(Path(__file__).parent), autoescape=True)
    env.filters["pct"] = lambda x: "—" if x is None else f"{float(x):.1%}"
    env.filters["cls"] = lambda x: "高" if float(x) else "低"
    result = env.get_template("lab_report.html").render(
        report=report, groups=groups, predictions=predictions, width=width)
    (root/"report.html").write_text(result, encoding="utf-8")
    print("分窗、预测目标、基线及矩阵核对通过", len(index), len(predictions))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("result", type=Path)
    p.add_argument("csv", nargs="+", type=Path)
    args = p.parse_args()
    build(args.result, args.csv)
