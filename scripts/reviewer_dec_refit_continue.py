"""Continue the registered REFIT study and record households that cannot be evaluated."""

import argparse
import math
import subprocess
import sys
from pathlib import Path

import numpy as np

from publication_benchmark import sha256
from reviewer_benchmark import exclusive, publish, read_csv, read_json
from reviewer_dec_checkpoint import atomic_rows, attempt, checkpoint, commit, frozen_plan
from reviewer_dec_refit import BIN, HOUSES, eligible, evaluate, make_plan, plan_identity, prepare, raw_file


def unavailable_reason(house, error):
    return {
        f"House {house}: no eligible decisions in a locked split": "no_eligible_decisions",
        f"House {house}: one class in a locked split; do not substitute another test house": "single_class",
        "Too few training patterns for the locked common feature count": "insufficient_training_patterns",
    }.get(str(error))


def audit_unavailable(path, protocol):
    # Re-read only when the frozen evaluator rejects a household before writing its split audit.
    stamps, _, utility, _, origin, stop, preparation = prepare(path, protocol)
    a, b = (origin + math.floor((stop - origin) * protocol[name] / BIN) * BIN
            for name in ("train_end", "validation_end"))
    history = max(6, protocol["max_len"])
    ends = {name: eligible(stamps, lo, hi, history)
            for name, lo, hi in (("train", origin, a), ("validation", a, b), ("test", b, stop))}
    prefix = np.r_[0, np.cumsum(utility)]
    targets = {name: prefix[idx + 7] - prefix[idx + 1] for name, idx in ends.items()}
    cutoff = float(np.quantile(targets["train"], protocol["event_train_quantile"])) if len(ends["train"]) else None
    splits = {}
    for name, target in targets.items():
        positives = int(np.count_nonzero(target >= cutoff)) if cutoff is not None else None
        splits[name] = dict(n=len(target), positives=positives,
                            negatives=len(target) - positives if positives is not None else None)
    return dict(utc_bin_start=origin, utc_bin_stop=stop, cutoffs=dict(train_end=a, validation_end=b,
                train_threshold_wh=cutoff), preparation=preparation, splits=splits)


def run_house(out, plan, house):
    path = Path(plan["identity"]["files"][house])
    if sha256(path) != plan["input_sha256"][house]:
        raise ValueError(f"Frozen input changed: {path}")
    key = f"house-{house}"
    folder = attempt(out, key)
    protocol = plan["identity"]["protocol"]
    print(f"Evaluating House {house}: {folder}", flush=True)
    state = dict(house=house, status="evaluated", reason="", stage_details="")
    try:
        evaluate(house, path, folder, protocol)
    except ValueError as error:
        reason = unavailable_reason(house, error)
        if reason is None:
            raise
        details = audit_unavailable(path, protocol)
        publish(folder / "split_audit.json", dict(house=house, **details))
        splits = details["splits"]
        if reason == "no_eligible_decisions":
            affected = [name for name, split in splits.items() if split["n"] == 0]
        elif reason == "single_class":
            affected = [name for name, split in splits.items() if split["n"] > 0 and 0 in (split["positives"], split["negatives"])]
        else:
            affected = ["train"]
        state.update(status="unevaluable", reason=reason, stage_details=", ".join(affected), error=str(error))
        print(f"House {house}: {reason} ({state['stage_details']}). No model metrics for this household.", flush=True)
    publish(folder / "evaluation_status.json", dict(state, workflow_sha256=sha256(Path(__file__))))
    commit(out, key, folder)
    return folder


def write_reports(out, finished):
    summaries, metrics, comparisons = [], [], []
    for house, folder in finished.items():
        audit = read_json(folder / "split_audit.json")
        status = folder / "evaluation_status.json"
        state = read_json(status) if status.is_file() else dict(house=house, status="evaluated", reason="", stage_details="")
        summary = {key: state[key] for key in ("house", "status", "reason", "stage_details")}
        for name, split in audit["splits"].items():
            summary.update({f"{name}_n": split["n"], f"{name}_positives": split["positives"]})
        summaries.append(summary)
        if state["status"] == "evaluated":
            metrics.extend(read_csv(folder / "test_metrics.csv"))
            comparisons.extend(read_csv(folder / "paired_ap.csv"))
    # Keep unavailable results explicit, including the case where every household fails eligibility.
    if not metrics:
        metrics = [dict(house=row["house"], method="", test_ap="", status="unevaluable") for row in summaries]
    if not comparisons:
        comparisons = [dict(house=row["house"], comparator="", delta_ap="", interval_status="unevaluable") for row in summaries]
    reports = {"test_metrics.csv": metrics, "paired_ap.csv": comparisons, "house_status.csv": summaries}
    for name, rows in reports.items():
        atomic_rows(out / name, rows)
    evaluated = [row["house"] for row in summaries if row["status"] == "evaluated"]
    unevaluable = [row["house"] for row in summaries if row["status"] == "unevaluable"]
    publish(out / "completion.json", dict(status="COMPLETE", profile="full", households=list(finished),
            evaluated_households=evaluated, unevaluable_households=unevaluable,
            protocol_sha256=sha256(out / "protocol.json"), report_sha256={name: sha256(out / name) for name in reports},
            scope="Per-house holdouts using the registered thresholds. No model metrics for unevaluable households."))
    print(f"REFIT complete: {len(evaluated)} evaluated and {len(unevaluable)} unevaluable. See {out / 'house_status.csv'}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir", type=Path, required=True)
    parser.add_argument("--rawdir", type=Path, required=True)
    args = parser.parse_args()
    out, raw = args.outdir.resolve(), args.rawdir.resolve()
    try:
        if any(not raw_file(raw, house).is_file() for house in HOUSES):
            downloader = Path(__file__).with_name("reviewer_dec_refit_download.py")
            subprocess.run([sys.executable, "-X", "utf8", str(downloader), "--rawdir", str(raw)], check=True)
        with exclusive(out):
            identity = plan_identity("full", raw)
            plan = frozen_plan(out, identity, lambda: make_plan(out, identity))
            finished = {house: checkpoint(out, f"house-{house}") for house in plan["houses"]}
            print(f"REFIT/full: {sum(path is not None for path in finished.values())}/{len(finished)} households recorded.", flush=True)
            for house, folder in finished.items():
                if folder is None:
                    finished[house] = run_house(out, plan, house)
            write_reports(out, finished)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(2, f"ERROR: {error}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Interrupted. Run the same command to continue from the last checkpoint.\n")


if __name__ == "__main__":
    main()
