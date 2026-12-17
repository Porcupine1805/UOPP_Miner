"""Register and evaluate an external source for next-hour appliance energy alerts."""

import argparse
import csv
import json
import math
import platform
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from publication_benchmark import sha256, write_json, write_rows

PROTOCOL = dict(source="UCI Appliances Energy Prediction (Candanedo, 2017, doi:10.24432/C5VC8G)",
                expected_rows=19735, step_seconds=600, train_end=0.55, validation_end=0.75,
                event_train_quantile=0.90, alert_budget=0.10, min_len=3, max_len=6, min_support=5, k=20,
                alpha=0.5, lambda_decay=0, c_grid=[0.01, 0.1, 1.0, 10.0], bootstrap_days=[7, 14, 28],
                bootstrap_repeats=1000, seed=20261125, primary="utility minus frequency (test AP)")


def load(source):
    t, x, u = [], [], []
    with source.open(newline="", encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            t.append(datetime.fromisoformat(row["date"]))
            x.append(float(row["T2"]))
            u.append(float(row["Appliances"]))
    if len(t) != PROTOCOL["expected_rows"]:
        raise ValueError("Input must contain the 19,735 UCI records")
    origin = t[0]
    seconds = np.array([int((value - origin).total_seconds()) for value in t], dtype=np.int64)
    if np.any(np.diff(seconds) <= 0) or not np.isfinite(x).all() or not np.isfinite(u).all() or min(u) < 0:
        raise ValueError("Expected finite T2, nonnegative finite Appliances and strictly increasing timestamps")
    return t, seconds, x, np.array(u)


def ordinal(values):
    ranks = {value: i for i, value in enumerate(sorted(values), 1)}
    return tuple(ranks[v] for v in values) if len(ranks) == len(values) else None


def select(x, u, time, p):
    rng = np.random.default_rng(p["seed"])
    per_day = 86400 // p["step_seconds"]
    whole = len(u) // per_day
    permuted = u.copy()
    permuted[:whole * per_day] = rng.permutation(u[:whole * per_day].reshape(whole, per_day), axis=0).ravel()
    gaps_before = np.r_[0, np.cumsum(np.diff(time) != p["step_seconds"])]
    starts = defaultdict(list)
    for m in range(p["min_len"], p["max_len"] + 1):
        for s in range(len(x) - m + 1):
            if gaps_before[s + m - 1] != gaps_before[s]:
                continue
            pattern = ordinal(x[s:s + m])
            if pattern is not None:
                starts[pattern].append(s)
    prefix = np.r_[0, np.cumsum(u)]
    shuffled_prefix = np.r_[0, np.cumsum(permuted)]
    inventory = []
    for pattern, occurrences in starts.items():
        support = len(occurrences)
        if support < p["min_support"]:
            continue
        indices = np.array(occurrences)
        gaps = [b - a for a, b in zip(occurrences, occurrences[1:])]
        moment = len(gaps) * sum(g * g for g in gaps) - sum(gaps) ** 2
        regularity = 1 / (1 + math.sqrt(moment) / sum(gaps)) if len(gaps) >= 2 else 0.0
        factor = p["alpha"] + (1 - p["alpha"]) * regularity
        m = len(pattern)
        inventory.append(dict(pattern=pattern, support=support, frequency=support, stability=regularity,
                              utility=float(np.sum(prefix[indices + m] - prefix[indices])) / m * factor,
                              constant_utility=support * factor,
                              shuffled_utility=float(np.sum(shuffled_prefix[indices + m] - shuffled_prefix[indices])) / m * factor))
    if len(inventory) < p["k"]:
        raise ValueError("Too few training patterns for the locked common feature count")
    methods = ("frequency", "utility", "constant_utility", "shuffled_utility", "stability")
    return {method: [r["pattern"] for r in sorted(inventory, key=lambda r: (-r[method], -r["support"], r["pattern"]))[:p["k"]]]
            for method in methods}, inventory


def eligible(seconds, lo, hi, step, history):
    # Feature time is i. The target is the sum of intervals i+1 through i+6.
    ends = np.arange(lo + history - 1, hi - 6)
    # Verify every adjacency rather than just the total elapsed duration.
    gaps = np.r_[0, np.cumsum(np.diff(seconds) != step)]
    return ends[gaps[ends + 6] == gaps[ends - history + 1]]


def features(stamps, x, u, ends, patterns):
    columns = {p: i for i, p in enumerate(patterns, 7)}
    lengths = sorted({len(p) for p in patterns})
    result = np.zeros((len(ends), 7 + len(patterns)))
    for row, i in enumerate(ends):
        t = stamps[i]
        hour = 2 * math.pi * (t.hour * 60 + t.minute) / 1440
        week = 2 * math.pi * t.weekday() / 7
        result[row, :7] = [u[i], sum(u[i - 5:i + 1]), x[i], math.sin(hour), math.cos(hour), math.sin(week), math.cos(week)]
        for length in lengths:
            p = ordinal(x[i - length + 1:i + 1])
            if p in columns:
                result[row, columns[p]] = 1
    return result


def register(source, out, *, synthetic=False):
    out.mkdir(parents=True)
    record = dict(registered_utc=datetime.now(timezone.utc).isoformat(), source=str(source.resolve()),
                  input_sha256=sha256(source), implementation_sha256=sha256(Path(__file__)),
                  protocol=PROTOCOL, numpy=np.__version__, sklearn=sklearn.__version__,
                  python=platform.python_version(), purpose="synthetic plumbing test" if synthetic else "single-house external source")
    path = out / "registration.json"
    write_json(path, record)
    (out / "registration.sha256").write_text(sha256(path) + "\n", encoding="ascii")
    return path


def evaluate(registration, out):
    record = json.loads(registration.read_text(encoding="utf-8"))
    source = Path(record["source"])
    if ((registration.parent / "registration.sha256").read_text(encoding="ascii").strip() != sha256(registration)
            or record["input_sha256"] != sha256(source) or record["implementation_sha256"] != sha256(Path(__file__))
            or record["numpy"] != np.__version__ or record["sklearn"] != sklearn.__version__
            or record["python"] != platform.python_version()):
        raise ValueError("Registration, source, evaluator or environment changed")
    out.mkdir(parents=True)
    write_json(out / "registered_protocol.json", record)
    p = record["protocol"]
    times, seconds, x, u = load(source)
    n = len(times)
    a, b = int(n * p["train_end"]), int(n * p["validation_end"])
    parts = {label: eligible(seconds, lo, hi, p["step_seconds"], max(6, p["max_len"]))
             for label, lo, hi in (("train", 0, a), ("validation", a, b), ("test", b, n))}
    prefix = np.r_[0, np.cumsum(u)]
    target = {label: prefix[ends + 7] - prefix[ends + 1] for label, ends in parts.items()}
    cutoff = np.quantile(target["train"], p["event_train_quantile"])
    y = {label: (value >= cutoff).astype(int) for label, value in target.items()}
    if any(len(set(labels)) != 2 for labels in y.values()):
        raise ValueError("The frozen event definition requires both classes in all temporal partitions")
    selected, inventory = select(x[:a], u[:a], seconds[:a], p)
    selected["controls_only"] = []
    write_json(out / "training_patterns.json", selected)
    write_rows(out / "training_inventory.csv", inventory)
    write_json(out / "split_audit.json", dict(target="Wh from the six strictly future ten-minute intervals",
               cutoff_wh=float(cutoff), gaps=int(np.count_nonzero(np.diff(seconds) != p["step_seconds"])),
               splits={label: dict(n=len(ends), prevalence=float(y[label].mean()),
                                   first_decision=times[ends[0]].isoformat(), last_target=times[ends[-1] + 6].isoformat())
                       for label, ends in parts.items()}))

    predictions, metrics, grid = {}, [], []
    for method, patterns in selected.items():
        xs = {label: features(times, x, u, ends, patterns) for label, ends in parts.items() if label != "test"}
        best = None
        for c in p["c_grid"]:
            model = make_pipeline(StandardScaler(), LogisticRegression(C=c, max_iter=3000, solver="lbfgs"))
            model.fit(xs["train"], y["train"])
            ap = average_precision_score(y["validation"], model.predict_proba(xs["validation"])[:, 1])
            grid.append(dict(method=method, c=c, validation_ap=ap))
            if best is None or ap > best[0]:
                best = ap, c, model
        ap, c, model = best
        predictions[method] = model.predict_proba(features(times, x, u, parts["test"], patterns))[:, 1]
        prob, truth = predictions[method], y["test"]
        budget = max(1, int(len(prob) * p["alert_budget"]))
        flagged = np.argsort(-prob, kind="stable")[:budget]
        metrics.append(dict(method=method, features=len(patterns) + 7, selected_patterns=len(patterns),
                            validation_ap=ap, tuned_c=c, test_ap=average_precision_score(truth, prob),
                            brier=brier_score_loss(truth, prob), logloss=log_loss(truth, prob),
                            test_prevalence=float(truth.mean()), budget_alerts=budget,
                            precision_at_budget=float(truth[flagged].mean()),
                            recall_at_budget=float(truth[flagged].sum() / truth.sum())))
    write_rows(out / "test_metrics.csv", metrics)
    write_rows(out / "validation_grid.csv", grid)
    write_rows(out / "test_predictions.csv",
               [dict(decision=times[i].isoformat(), target_start=times[i + 1].isoformat(),
                     target_end=times[i + 6].isoformat(), energy_wh=target["test"][j], high_energy=y["test"][j],
                     **{method: value[j] for method, value in predictions.items()})
                for j, i in enumerate(parts["test"])])
    boot = paired_ap(seconds[parts["test"]], y["test"], predictions, p)
    write_rows(out / "paired_ap.csv", boot)
    write_json(out / "completion.json", dict(purpose=record["purpose"], registration_sha256=sha256(registration),
                                             scope="One test series; ranking at the fixed budget is retrospective",
                                             primary=next(r for r in boot if r["comparator"] == "frequency" and r["block_days"] == 7)))


def paired_ap(seconds, truth, predictions, p):
    results = []
    rng = np.random.default_rng(p["seed"])
    observed = {method: average_precision_score(truth, prob) for method, prob in predictions.items()}
    for days in p["bootstrap_days"]:
        block = days * 86400
        observed_span = seconds[-1] - seconds[0] + p["step_seconds"]
        equivalent = observed_span / block
        starts = np.flatnonzero(seconds <= seconds[-1] + p["step_seconds"] - block)
        ends = np.searchsorted(seconds, seconds + block)
        comparators = {method: [] for method in predictions if method != "utility"}
        if equivalent >= 4:
            for _ in range(p["bootstrap_repeats"]):
                sampled = rng.choice(starts, size=math.ceil(equivalent), replace=True)
                idx = np.concatenate([np.arange(start, ends[start]) for start in sampled])[:len(truth)]
                yy = truth[idx]
                if len(set(yy)) < 2:
                    continue
                ap = average_precision_score(yy, predictions["utility"][idx])
                for name, values in comparators.items():
                    values.append(ap - average_precision_score(yy, predictions[name][idx]))
        for method, values in comparators.items():
            lo, hi = (float(v) for v in np.quantile(values, [0.025, 0.975])) if values else (None, None)
            results.append(dict(comparator=method, block_days=days, approximate_blocks_in_span=equivalent,
                                delta_ap=float(observed["utility"] - observed[method]),
                                ci_low=lo, ci_high=hi, successful_resamples=len(values),
                                interval_status="computed" if values else "insufficient calendar span"))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action, parameter in (("register", "input"), ("evaluate", "registration"), ("selftest", None)):
        command = commands.add_parser(action)
        if parameter:
            command.add_argument("--" + parameter, type=Path, required=True)
        command.add_argument("--outdir", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "register":
        print(register(args.input, args.outdir))
    elif args.action == "evaluate":
        evaluate(args.registration, args.outdir)
    else:
        args.outdir.mkdir(parents=True)
        source = args.outdir / "synthetic.csv"
        rng = np.random.default_rng(42)
        t0 = datetime(2016, 1, 1)
        with source.open("w", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            writer.writerow(("date", "T2", "Appliances"))
            for i in range(PROTOCOL["expected_rows"]):
                writer.writerow((t0 + timedelta(minutes=10 * i), rng.normal(), rng.integers(10, 500)))
        registration = register(source, args.outdir / "locked", synthetic=True)
        evaluate(registration, args.outdir / "output")
        print("Synthetic protocol passed.")


if __name__ == "__main__":
    main()
