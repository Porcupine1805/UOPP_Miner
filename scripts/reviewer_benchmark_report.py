"""Summaries from completed, hash-verified reviewer benchmark blocks."""

import math
import random
import statistics
from collections import defaultdict
from datetime import datetime

from publication_benchmark import compare_patterns, write_json, write_rows
from reviewer_benchmark import SEED, read_csv


def quantiles(values):
    return [statistics.median(values), *[statistics.quantiles(values, n=4, method="inclusive")[i]
                                           if len(values) > 1 else values[0] for i in (0, 2)]]


def flatten(row):
    return {**{key: value for key, value in row.items()
               if key not in {"parameters", "host_before", "host_after", "metrics", "jvm", "hashes"}},
            **row["metrics"], **row["jvm"], "dataset": row["dataset"], "pattern_sha256": row["hashes"]["patterns.csv"]}


def variability(out, measured):
    import matplotlib
    matplotlib.use("Agg")
    matplotlib.rcParams["pdf.fonttype"] = 42
    import matplotlib.pyplot as plt

    pairs = defaultdict(dict)
    for row, _ in measured:
        pairs[row["method"], row["session"], row["block"]][row["setting"]] = row
    charts = out / "charts"
    charts.mkdir(exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(8.4, 3.7), layout="constrained")
    summaries = []
    rng = random.Random(SEED)
    for ax, method in zip(axes, ("growth", "window-utility"), strict=True):
        sessions = defaultdict(list)
        for (miner, session, block), pair in pairs.items():
            if miner != method:
                continue
            a, b = (float(pair[setting]["metrics"]["runtime_ms"]) for setting in ("after-jena", "after-prefix"))
            ax.plot([0, 1], [a, b], marker=".", alpha=0.55, linewidth=0.8)
            sessions[session].append(b / a)
        observed = [ratio for group in sessions.values() for ratio in group]
        boot = []
        if len(observed) >= 10:
            for _ in range(4000):
                # Preserve chronological pairs and observed session composition.
                boot.append(statistics.median(r for group in sessions.values() for r in rng.choices(group, k=len(group))))
        ci = statistics.quantiles(boot, n=40, method="inclusive") if boot else []
        median, q25, q75 = quantiles(observed)
        summaries.append(dict(method=method, pairs=len(observed), sessions=len(sessions),
                              median_paired_runtime_ratio_prefix_over_jena=median, q25=q25, q75=q75,
                              bootstrap_ci_low=ci[0] if ci else None, bootstrap_ci_high=ci[-1] if ci else None))
        ax.set_xticks([0, 1], ["After Jena workload", "After Household prefix"])
        ax.set_ylabel("Mining time (ms)")
        ax.set_title("Cached growth" if method == "growth" else "Window utility")
    fig.savefig(charts / "household_session_effect.pdf")
    plt.close(fig)
    write_rows(out / "paired_schedule_ratios.csv", summaries)


def topk_changes(out, groups):
    comparisons = []
    for (dataset, setting, _), (row, path) in sorted(groups.items()):
        if setting.startswith(("b1-", "b2-")):
            reference = "b0-" + setting.split("-", 1)[1]
        elif setting.startswith(("elapsed-", "matched-", "alpha-", "observed-", "position-")):
            reference = "alpha-a0.5"
        else:
            continue
        if setting == reference:
            continue
        baseline, baseline_path = groups[dataset, reference, row["method"]]
        left, right = read_csv(baseline_path), read_csv(path)
        a = {p["pattern"]: i for i, p in enumerate(left, 1)}
        b = {p["pattern"]: i for i, p in enumerate(right, 1)}
        common, union = a.keys() & b.keys(), a.keys() | b.keys()
        retention = None
        if setting.startswith(("b", "alpha-")):
            alpha = float(baseline["parameters"]["alpha"])
            def reference_total(patterns):
                return math.fsum(float(p["utility_score"]) *
                                 (alpha + (1 - alpha) * (float(p["stability"]) if int(p["support"]) >= 3 else 0.0))
                                 for p in patterns)
            denominator = reference_total(left)
            retention = reference_total(right) / denominator if denominator else None
        comparisons.append(dict(dataset=dataset, reference=reference, setting=setting,
                                reference_count=len(left), variant_count=len(right), common=len(common),
                                jaccard=len(common) / len(union) if union else 1.0,
                                mean_abs_rank_shift=statistics.mean(abs(a[p] - b[p]) for p in common) if common else None,
                                changed_common_ranks=sum(a[p] != b[p] for p in common),
                                reference_objective_retention=retention,
                                matched_clock_comparison=compare_patterns(baseline_path, path) if setting == "matched-clock" else None,
                                reference_support_under_3=sum(int(p["support"]) < 3 for p in left),
                                variant_support_under_3=sum(int(p["support"]) < 3 for p in right)))
    write_rows(out / "topk_changes.csv", comparisons)


def envelope_tightness(out, measured):
    records, summary = [], []
    for row, path in measured:
        patterns = read_csv(path)
        best_descendant = {}
        for item in patterns:
            ranks = [int(r) for r in item["pattern"].split("-")]
            for length in range(3, len(ranks)):
                prefix = ranks[:length]
                standardize = {r: i for i, r in enumerate(sorted(prefix), 1)}
                code = "-".join(str(standardize[r]) for r in prefix)
                score = float(item["score"])
                if code not in best_descendant or score > best_descendant[code][0]:
                    best_descendant[code] = score, item["pattern"]
        by_length = defaultdict(list)
        for item in patterns:
            length = int(item["length"])
            if length >= row["parameters"]["maxLen"]:
                continue
            ruob = float(item["ruob"])
            score, child = best_descendant.get(item["pattern"], (None, None))
            ratio = score / ruob if score is not None and ruob > 0 else None
            rec = dict(dataset=row["dataset"], pattern=item["pattern"], length=length,
                       support=item["support"], ruob=ruob, best_proper_descendant=child,
                       best_descendant_q=score, q_over_ruob=ratio,
                       signed_slack=ruob - score if score is not None else None)
            records.append(rec)
            by_length[length].append(rec)
        for length, items in sorted(by_length.items()):
            ratios = [x["q_over_ruob"] for x in items if x["q_over_ruob"] is not None]
            median, q25, q75 = quantiles(ratios) if ratios else [None] * 3
            summary.append(dict(dataset=row["dataset"], length=length, viable_parents=len(items),
                                no_feasible_descendant=sum(x["best_proper_descendant"] is None for x in items),
                                descendant_q_over_ruob_median=median, q25=q25, q75=q75,
                                negative_binary64_slacks=sum(x["signed_slack"] is not None and x["signed_slack"] < 0 for x in items)))
    write_rows(out / "envelope_tightness.csv", records)
    write_rows(out / "envelope_tightness_summary.csv", summary)


def report(out, protocol, selected):
    measured = [(row, path) for row, path in selected if row["role"] == "measured"]
    previous = {}
    run_rows = []
    for row, _ in selected:
        started, ended = (datetime.fromisoformat(row[key]) for key in ("started_utc", "ended_utc"))
        session = row["session"]
        wait = (started - previous[session]).total_seconds() if session in previous else None
        run_rows.append(dict(flatten(row), seconds_since_previous_jvm=wait))
        previous[session] = ended
    write_rows(out / "run_level.csv", run_rows)
    write_rows(out / "host_telemetry.csv",
               [dict(slot=row["id"], block=row["block"], session=row["session"], point=point,
                     timestamp_utc=row[timestamp], **row["host_" + point])
                for row, _ in selected for point, timestamp in (("before", "started_utc"), ("after", "ended_utc"))])
    groups = defaultdict(list)
    for row, path in measured:
        groups[row["dataset"], row["setting"], row["method"]].append((row, path))
    summaries, checks = [], []
    for (dataset, setting, method), group in sorted(groups.items()):
        stats = {}
        for metric in ("runtime_ms", "peak_rss_mib", "wall_seconds", "load_ms", "nodes_visited", "utility_prunes"):
            values = [float(v) for row, _ in group if (v := flatten(row).get(metric)) is not None]
            if values:
                stats.update({f"{metric}_{q}": v for q, v in zip(("median", "q25", "q75"), quantiles(values), strict=True)})
        summaries.append(dict(dataset=dataset, setting=setting, method=method, n=len(group), **stats))
        for row, path in group[1:]:
            checks.append(dict(slot=row["id"], comparison="repeat", status=compare_patterns(group[0][1], path)))
    phase = protocol["phase"]
    if phase in {"indexed", "variability"}:
        reference = "nobound" if phase == "indexed" else "growth"
        matched = {(row["dataset"], row["setting"], row["repetition"]): path
                   for row, path in measured if row["method"] == reference}
        for row, path in measured:
            if row["method"] != reference:
                key = (row["dataset"], row["setting"], row["repetition"])
                checks.append(dict(slot=row["id"], comparison=reference, status=compare_patterns(matched[key], path)))
    write_rows(out / "summary_median_q25_q75.csv", summaries)
    write_rows(out / "correctness.csv", checks)
    if phase == "variability":
        variability(out, measured)
    elif phase == "indexed":
        write_rows(out / "matched_timing_ratios.csv",
                   [dict(dataset=row["dataset"], method=row["method"], repetition=row["repetition"],
                         nobound_over_method=float(nobound["metrics"]["runtime_ms"]) / float(row["metrics"]["runtime_ms"]),
                         nodes_visited=row["metrics"]["nodes_visited"], utility_prunes=row["metrics"]["utility_prunes"])
                    for row, _ in measured if row["method"] != "nobound"
                    for nobound in [next(item for item, _ in groups[row["dataset"], "base", "nobound"]
                                        if item["repetition"] == row["repetition"])]])
    elif phase == "model":
        topk_changes(out, {key: value[0] for key, value in groups.items()})
    elif phase == "tightness":
        envelope_tightness(out, measured)
    all_attempts = list((out / "attempts").rglob("command.json"))
    failed = sum(rec["status"] != "PASS" for rec in checks)
    write_json(out / "completion.json", dict(phase=phase, profile=protocol["profile"], selected=len(selected),
                                             measured=len(measured), launched_attempts=len(all_attempts),
                                             comparisons=len(checks), comparison_failures=failed))
    if failed:
        raise ValueError(f"{failed} same-task disagreements. See {out / 'correctness.csv'}")
