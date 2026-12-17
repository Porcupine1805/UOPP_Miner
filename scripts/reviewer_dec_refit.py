"""Locked, spatially separate REFIT holdouts for measured electricity usage."""

import argparse
import csv
import hashlib
import math
import platform
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from publication_benchmark import sha256, write_rows
from reviewer_benchmark import exclusive, now, publish, read_csv, read_json
from reviewer_dec_checkpoint import atomic_rows, attempt, checkpoint, commit, frozen_plan
from reviewer_outcome import features, paired_ap, select

HOUSES = {1: "f5336d80c700f866af0d997ea8d39146", 2: "13957fd139bf8f6ba8bceea36e85bb3d",
          3: "ab6e34ea386eb4563bfcb9762619dc8f"}
RECORD = "https://zenodo.org/records/5063428"
APPLIANCES = tuple(f"Appliance{i}" for i in range(1, 10))
BIN = 600


def raw_file(raw, house):
    return raw / f"CLEAN_House{house}.csv"


def md5(path):
    # Publisher's transport checksum. Protocols and checkpoints separately use SHA-256.
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, lambda: hashlib.md5(usedforsecurity=False)).hexdigest()


def download(raw):
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if not curl:
        raise ValueError("curl is required for download. Alternatively place the three verified CSVs in --rawdir.")
    with exclusive(raw):
        for house, digest in HOUSES.items():
            file = raw_file(raw, house)
            part = file.with_suffix(".csv.part")
            if file.is_file():
                if md5(file) != digest:
                    raise ValueError(f"Publisher checksum mismatch: {file}")
                print(f"House {house}: verified existing CSV", flush=True)
                continue
            if not part.is_file() or md5(part) != digest:
                print(f"House {house}: downloading or resuming {part}", flush=True)
                subprocess.run([curl, "--fail", "--location", "--retry", "3", "--connect-timeout", "30",
                                "--continue-at", "-", "--output", str(part), f"{RECORD}/files/{file.name}?download=1"], check=True)
            if md5(part) != digest:
                raise ValueError(f"Publisher checksum mismatch. Keep the partial file for inspection: {part}")
            part.replace(file)


def options(smoke):
    return dict(source=RECORD, citation="Murray, Stankovic and Stankovic (2017), doi:10.1038/sdata.2016.122",
                step_seconds=BIN, days=24 if smoke else 365, min_coverage_s=480, max_sample_s=16,
                train_end=0.55, validation_end=0.75, event_train_quantile=0.90, alert_budget=0.10,
                min_len=3, max_len=6, min_support=5, k=20, alpha=0.5, lambda_decay=0,
                c_grid=[0.01, 0.1, 1.0, 10.0], bootstrap_days=[1, 2] if smoke else [7, 14, 28],
                bootstrap_repeats=40 if smoke else 1000, seed=20261213, primary="within-house utility minus frequency, AP")


def generate_fixture(path, house):
    rng = np.random.default_rng(house)
    origin = 1451606400
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("Unix", "Aggregate", *APPLIANCES, "Issues"))
        for bin_index in range(options(True)["days"] * 144 + 2):
            energy = float(rng.uniform(50, 900))
            aggregate = energy + float(rng.uniform(1, 800))
            for offset in range(12, BIN + 1, 12):
                writer.writerow((origin + BIN * bin_index + offset, aggregate, energy, *([0] * 8), 0))


def plan_identity(profile, raw):
    smoke = profile == "smoke"
    files = {str(h): str(raw_file(raw, h)) for h in HOUSES}
    return dict(profile=profile, files=files, expected_md5={} if smoke else {str(h): md for h, md in HOUSES.items()},
                protocol=options(smoke), python=platform.python_version(), numpy=np.__version__, sklearn=sklearn.__version__,
                source={name: sha256(Path(__file__).with_name(name)) for name in (
                    "reviewer_dec_refit.py", "reviewer_dec_checkpoint.py", "reviewer_benchmark.py", "reviewer_outcome.py", "publication_benchmark.py")})


def make_plan(out, identity):
    smoke = identity["profile"] == "smoke"
    inputs = {}
    for house, name in identity["files"].items():
        path = Path(name)
        if smoke and not path.exists():
            tmp = path.with_suffix(".fixture-part")
            if tmp.exists():
                tmp.unlink()  # Only incomplete synthetic fixtures in this campaign.
            generate_fixture(tmp, int(house))
            tmp.replace(path)
        if not path.is_file():
            raise ValueError(f"Missing {path}. Run download first or place the verified CSV in --rawdir.")
        if not smoke and md5(path) != identity["expected_md5"][house]:
            raise ValueError(f"Publisher checksum mismatch: {path}")
        inputs[house] = sha256(path)
    return dict(registered_utc=now(), houses=list(inputs), input_sha256=inputs)


def prepare(path, p):
    # R3 utility and independence: use measured aggregate watts and submeter Wh, with no cross-house fitting.
    bins = {}
    counters = dict(raw_rows_seen=0, flagged_or_invalid_rows=0, duplicate_or_backward_rows=0)
    previous = origin = stop = None
    reaches_stop = False
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if not {"Unix", "Aggregate", *APPLIANCES}.issubset(reader.fieldnames or ()):
            raise ValueError(f"Unexpected REFIT schema: {path}")
        for row in reader:
            t = int(row["Unix"])
            if origin is None:
                origin = (t // BIN + 1) * BIN
                stop = origin + p["days"] * 86400
            if t > stop:
                reaches_stop = True
                break
            counters["raw_rows_seen"] += 1
            if previous is not None and t <= previous:
                counters["duplicate_or_backward_rows"] += 1
                continue
            base = (t - 1) // BIN * BIN
            # A sample contributes only to its own completed bin, using earlier timestamps only.
            begin = max(base, t - p["max_sample_s"], previous if previous is not None else t)
            previous = t
            if base < origin:
                continue
            try:
                watts = [float(row[name]) for name in ("Aggregate", *APPLIANCES)]
                valid = all(math.isfinite(w) and w >= 0 for w in watts)
                if "Issues" in row:
                    valid = valid and float(row["Issues"]) == 0
            except (TypeError, ValueError):
                valid = False
            if not valid:
                counters["flagged_or_invalid_rows"] += 1
                continue
            seconds = t - begin
            coverage, aggregate, submeter = bins.get(base + BIN, (0, 0.0, 0.0))
            bins[base + BIN] = (coverage + seconds, aggregate + watts[0] * seconds, submeter + sum(watts[1:]) * seconds)
    if origin is None or previous is None or not reaches_stop and previous < stop - BIN:
        raise ValueError(f"Record does not cover the prespecified {p['days']}-day interval: {path}")
    rows = [(stamp, agg / seconds, sub * BIN / (3600 * seconds), seconds)
            for stamp, (seconds, agg, sub) in sorted(bins.items()) if seconds >= p["min_coverage_s"]]
    if not rows:
        raise ValueError(f"No bins reached minimum coverage in {path}")
    stamps, x, u, coverage = zip(*rows)
    return (np.array(stamps, dtype=np.int64), list(x), np.array(u), coverage, origin, stop,
            dict(counters, scheduled_bins=p["days"] * 144, accepted_bins=len(rows)))


def eligible(stamps, lo, hi, history):
    # Only histories wholly within the split and gap-free future targets are eligible.
    positions = np.arange(history - 1, len(stamps) - 6)
    gaps = np.r_[0, np.cumsum(np.diff(stamps) != BIN)]
    return positions[(stamps[positions - history + 1] > lo) & (stamps[positions + 6] <= hi)
                     & (gaps[positions + 6] == gaps[positions - history + 1])]


def evaluate(house, path, folder, p):
    stamps, x, u, coverage, origin, stop, audit = prepare(path, p)
    a, b = (origin + math.floor((stop - origin) * p[fraction] / BIN) * BIN
            for fraction in ("train_end", "validation_end"))
    history = max(6, p["max_len"])
    parts = {name: eligible(stamps, lo, hi, history)
             for name, lo, hi in (("train", origin, a), ("validation", a, b), ("test", b, stop))}
    if any(len(ends) == 0 for ends in parts.values()):
        raise ValueError(f"House {house}: no eligible decisions in a locked split")
    timeline = [datetime.fromtimestamp(int(stamp), timezone.utc) for stamp in stamps]
    prefix = np.r_[0, np.cumsum(u)]
    targets = {name: prefix[ends + 7] - prefix[ends + 1] for name, ends in parts.items()}
    cutoff = float(np.quantile(targets["train"], p["event_train_quantile"]))
    truth = {name: (values >= cutoff).astype(int) for name, values in targets.items()}
    if any(np.unique(y).size != 2 for y in truth.values()):
        raise ValueError(f"House {house}: one class in a locked split; do not substitute another test house")
    train_n = np.searchsorted(stamps, a, side="right")
    patterns, inventory = select(x[:train_n], u[:train_n], stamps[:train_n], p)
    # Primary comparison plus constant-utility and stability controls. The older row-block shuffle
    # assumes contiguous positions; it is excluded here because this is a calendar-gapped input.
    patterns.pop("shuffled_utility")
    patterns["controls_only"] = []
    predict, metrics, tuning = {}, [], []
    publish(folder / "split_audit.json", dict(house=house, utc_bin_start=origin, utc_bin_stop=stop,
        cutoffs=dict(train_end=a, validation_end=b, train_threshold_wh=cutoff), preparation=audit,
        splits={name: dict(n=len(ends), positives=int(truth[name].sum()), prevalence=float(truth[name].mean()),
                           first_history=timeline[ends[0] - history + 1].isoformat(), last_target=timeline[ends[-1] + 6].isoformat())
                for name, ends in parts.items()}))
    publish(folder / "training_patterns.json", patterns)
    write_rows(folder / "training_inventory.csv", [{k: v for k, v in row.items() if k != "shuffled_utility"} for row in inventory])
    for method, codes in patterns.items():
        matrices = {name: features(timeline, x, u, parts[name], codes) for name in ("train", "validation")}
        best = None
        for c in p["c_grid"]:
            model = make_pipeline(StandardScaler(), LogisticRegression(C=c, max_iter=3000, solver="lbfgs"))
            model.fit(matrices["train"], truth["train"])
            score = average_precision_score(truth["validation"], model.predict_proba(matrices["validation"])[:, 1])
            tuning.append(dict(method=method, c=c, validation_ap=score))
            if best is None or score > best[0]:
                best = (score, c, model)
        score, c, model = best
        probability = model.predict_proba(features(timeline, x, u, parts["test"], codes))[:, 1]
        predict[method] = probability
        y = truth["test"]
        budget = max(1, int(len(y) * p["alert_budget"]))
        flagged = np.argsort(-probability, kind="stable")[:budget]
        metrics.append(dict(house=house, method=method, test_n=len(y), positives=int(y.sum()),
                            prevalence=float(y.mean()), validation_ap=score, tuned_c=c,
                            test_ap=average_precision_score(y, probability), brier=brier_score_loss(y, probability),
                            log_loss=log_loss(y, probability), budget_alerts=budget,
                            precision_at_budget=float(y[flagged].mean()), recall_at_budget=float(y[flagged].sum() / y.sum())))
    ends = parts["test"]
    boot = paired_ap(stamps[ends], truth["test"], predict, p)
    # A long span of missing decisions is not evidence for additional observed blocks.
    for row in boot:
        effective = len(ends) * BIN / (row["block_days"] * 86400)
        row["observed_block_equivalents"] = effective
        if effective < 4:
            row.update(ci_low=None, ci_high=None, successful_resamples=0, interval_status="insufficient eligible decisions")
    write_rows(folder / "test_metrics.csv", metrics)
    write_rows(folder / "paired_ap.csv", [dict(house=house, **row) for row in boot])
    write_rows(folder / "validation_grid.csv", tuning)
    write_rows(folder / "test_predictions.csv", [dict(decision=timeline[i].isoformat(), energy_wh=targets["test"][j],
               event=int(truth["test"][j]), **{method: result[j] for method, result in predict.items()}) for j, i in enumerate(ends)])
    write_rows(folder / "prepared_bins.csv", [dict(end_utc=timeline[i].isoformat(), aggregate_w=x[i], submeter_wh=u[i],
               covered_seconds=coverage[i]) for i in range(len(stamps))])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("download", "plan", "run", "resume", "status", "report"))
    parser.add_argument("--outdir", type=Path, required=True)
    parser.add_argument("--rawdir", type=Path)
    parser.add_argument("--profile", choices=("smoke", "full"), default="full")
    args = parser.parse_args()
    out = args.outdir.resolve()
    if args.rawdir and args.profile == "smoke":
        parser.error("Smoke uses synthetic inputs in its own workspace")
    try:
        if args.action == "download":
            if args.profile == "smoke" or not args.rawdir:
                raise ValueError("Download needs --rawdir and the full profile")
            download(args.rawdir.resolve())
            return
        if args.action != "plan" and not (out / "protocol.json").is_file():
            raise ValueError(f"Missing plan in {out}. Run plan first.")
        with exclusive(out):
            if args.action in ("plan", "run", "resume"):
                if args.profile == "smoke":
                    raw = out / "work" / "synthetic"
                    raw.mkdir(parents=True, exist_ok=True)
                elif args.rawdir:
                    raw = args.rawdir.resolve()
                else:
                    raise ValueError("Use the same --rawdir with plan/run/resume")
                identity = plan_identity(args.profile, raw)
                plan = frozen_plan(out, identity, lambda: make_plan(out, identity))
            else:
                plan = read_json(out / "protocol.json")
                if plan["identity"]["profile"] != args.profile:
                    raise ValueError("Profile differs from the saved protocol")
            finished = {house: checkpoint(out, f"house-{house}") for house in plan["houses"]}
            print(f"REFIT/{args.profile}: {sum(folder is not None for folder in finished.values())}/{len(finished)} households", flush=True)
            if args.action in ("run", "resume"):
                for house, completed in finished.items():
                    if completed is not None:
                        continue
                    path = Path(identity["files"][house])
                    if sha256(path) != plan["input_sha256"][house]:
                        raise ValueError(f"Frozen input changed: {path}")
                    key = f"house-{house}"
                    folder = attempt(out, key)
                    print(f"Running {key}: {folder}", flush=True)
                    evaluate(house, path, folder, identity["protocol"])
                    commit(out, key, folder)
            elif args.action == "report":
                if any(folder is None for folder in finished.values()):
                    raise ValueError("Finish all registered households before writing the final report")
                reports = ("test_metrics.csv", "paired_ap.csv")
                for name in reports:
                    atomic_rows(out / name, [row for folder in finished.values() for row in read_csv(folder / name)])
                publish(out / "completion.json", dict(status="COMPLETE", profile=args.profile,
                    households=list(finished), protocol_sha256=sha256(out / "protocol.json"),
                    report_sha256={name: sha256(out / name) for name in reports},
                    scope="Per-house chronological holdouts within one external cohort; no pooling of windows or inference across all homes"))
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(2, f"ERROR: {error}\n")


if __name__ == "__main__":
    main()
