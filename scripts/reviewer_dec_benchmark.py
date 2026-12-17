"""Supplementary VJSTE benchmarks for RUOB selection, tied values and session variability."""

import argparse
import csv
import hashlib
import itertools
import math
import os
import platform
import random
import statistics
import subprocess
from collections import defaultdict
from pathlib import Path
from uuid import uuid4

import psutil

from publication_benchmark import ROOT, compare_patterns, java_executable, sha256
from reviewer_benchmark import BASE, HOUSEHOLD, SPECS, archived_input, build, exclusive, execute, now, publish, read_csv, read_json
from reviewer_benchmark_report import flatten, quantiles
from reviewer_dec_checkpoint import atomic_rows, attempt, checkpoint, commit, frozen_plan

SEED = 20261213
PILOT_VISIT_DROP = 0.30
TIE_SEEDS = (31, 47, 83)
TIMED = ROOT / "results/reviewer_followup_20261125/timed_data"
SHORT = dict(zip(SPECS, ("beijing", "jena", "household"), strict=True))


def fingerprint(phase, profile):
    java = java_executable()
    compiler = Path(java).with_name("javac.exe" if os.name == "nt" else "javac")
    if not compiler.is_file():
        raise ValueError(f"Install a JDK with javac beside java: {compiler}")
    version = subprocess.check_output([str(compiler), "-version"], stderr=subprocess.STDOUT, text=True).strip()
    if int(version.split()[1].split(".")[0]) < 21:
        raise ValueError("JDK 21 or later is required")
    files = sorted((ROOT / "src").rglob("*.java"))
    files += [ROOT / "scripts" / name for name in (
        "reviewer_dec_benchmark.py", "reviewer_dec_checkpoint.py", "publication_benchmark.py",
        "reviewer_data.py", "reviewer_benchmark.py", "reviewer_benchmark_report.py")]
    return dict(phase=phase, profile=profile, java=java, javac=str(compiler),
                javac_version=version, jdk_binaries={str(p): sha256(p) for p in (Path(java), compiler)},
                java_options={name: os.environ.get(name) for name in ("JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVAC_OPTIONS")},
                host=dict(name=platform.node(), os=platform.platform(), cpus=psutil.cpu_count(), ram=psutil.virtual_memory().total),
                python=platform.python_version(), psutil=psutil.__version__,
                source={str(f.relative_to(ROOT)): sha256(f) for f in files})


def write_input(folder, name, header, rows, source_hash):
    path = folder / (name + ".csv")
    count = 0
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)
            count += 1
    if not count:
        raise ValueError(f"Empty prepared input: {path}")
    return dict(path=str(path), n=count, sha256=sha256(path), parent_sha256=source_hash)


def prepare_policy(folder, name, record, smoke):
    # R3 practical RUOB: calibration and evaluation never share rows or windows.
    with Path(record["path"]).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        pilot_n = 200 if smoke else 10000
        limit = 400 if smoke else record["n"] - pilot_n
        return {stage: write_input(folder, name + "-" + stage, header, itertools.islice(reader, size), record["sha256"])
                for stage, size in (("pilot", pilot_n), ("evaluation", limit))}


def tie_break(rows, seed):
    # R3 ties: integer encodings preserve every unequal comparison; seeded ordering only breaks ties.
    def key(i):
        return (float(rows[i][0]), hashlib.sha256(f"{seed}:{i}".encode("ascii")).digest(), i)

    ranks = [0] * len(rows)
    for rank, i in enumerate(sorted(range(len(rows)), key=key), 1):
        ranks[i] = rank
    return [(rank, *row[1:]) for rank, row in zip(ranks, rows, strict=True)]


def prepare_sensitivity(folder, name, record, smoke):
    path = TIMED / (name + ".csv")
    if sha256(path) != record["output_sha256"]:
        raise ValueError(f"Prepared timestamp/mask file differs from the November manifest: {path}")
    limit = 360 if smoke else 20000
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        rows = list(itertools.islice(reader, limit))
    if header != ["value", "utility", "time_seconds", "observed"] or len(rows) != limit:
        raise ValueError(f"Unexpected prepared input schema/length: {path}")
    # Drop pre-specified short/long bursts without creating interpolated values. Both clocks see the same rows.
    kept = [row for i, row in enumerate(rows) if not 23 <= i % 127 < (33 if i // 127 % 2 == 0 else 53)]
    elapsed = int(kept[-1][2]) - int(kept[0][2])
    half_life = len(kept) * elapsed / (len(kept) - 1)
    variants = {"strict": rows, **{f"ties-{seed}": tie_break(rows, seed) for seed in TIE_SEEDS}, "thinned": kept}
    coverage = []
    for setting, values in variants.items():
        observed = [int(row[3]) for row in values]
        x = [float(row[0]) for row in values]
        for m in range(3, 9):
            eligible = ties = 0
            for i in range(len(values) - m + 1):
                if all(observed[i:i + m]):
                    eligible += 1
                    ties += int(len(set(x[i:i + m])) != m)
            coverage.append(dict(dataset=name, setting=setting, length=m, rows=len(values),
                                 eligible_windows=eligible, tie_windows=ties, valid_windows=eligible - ties))
    inputs = {setting: write_input(folder, name + "-" + setting, header, values, record["output_sha256"])
              for setting, values in variants.items()}
    return inputs, half_life, coverage


def schedule(args, out, identity):
    phase = args.phase
    smoke = args.profile == "smoke"
    rng = random.Random(SEED)
    work = out / "work" / uuid4().hex
    work.mkdir(parents=True)
    inputs, blocks, coverage, parents = {}, [], [], {}

    def job(dataset, input_key, method, setting, **overrides):
        n = inputs[input_key]["n"]
        params = dict(BASE, minSupport=max(5, math.ceil(n / 10000)), **{"lambda": math.log(2) / n})
        if smoke:
            params.update(k=10, maxLen=5)
        params.update(overrides)
        return dict(id=setting + "-" + method, dataset=input_key, source=dataset, method=method, setting=setting,
                    role="pilot" if setting == "pilot" else "measured", parameters=params)

    def block(key, jobs, session=0):
        if not session:
            rng.shuffle(jobs)
        blocks.append(dict(key=key, jobs=jobs, session=session))

    if phase == "policy":
        for name in SPECS:
            parent = archived_input(name)
            parents[name] = parent
            for stage, entry in prepare_policy(work, name, parent, smoke).items():
                inputs[f"{name}-{stage}"] = entry
            for label, conditions in (("base", {}), ("short-top20", {"maxLen": 6, "k": 20})) if not smoke else (("base", {}),):
                prefix = f"{SHORT[name]}--{label}"
                for stage in ("pilot", "evaluation"):
                    for rep in range(1, (6 if not smoke and stage == "evaluation" else 2)):
                        block(f"{prefix}--{stage}-{rep}", [job(name, f"{name}-{stage}", method, stage, **conditions)
                                                           for method in ("growth", "nobound")])
    elif phase == "sensitivity":
        entries = {item["dataset"]: item for item in read_json(TIMED / "manifest.json")}
        for name in SPECS:
            parent = archived_input(name)
            entry = entries[name]
            if entry["canonical_sha256"] != parent["sha256"]:
                raise ValueError(f"Timed data not aligned with canonical data: {name}")
            parents[name] = dict(path=str(TIMED / (name + ".csv")), sha256=entry["output_sha256"])
            new, half_life, counts = prepare_sensitivity(work, name, entry, smoke)
            inputs.update({f"{name}-{key}": value for key, value in new.items()})
            coverage.extend(counts)
            jobs = [job(name, f"{name}-{key}", "nobound", key, observedOnly="true")
                    for key in ("strict", *(f"ties-{seed}" for seed in TIE_SEEDS))]
            jobs += [job(name, f"{name}-thinned", "nobound", "position", observedOnly="true"),
                     job(name, f"{name}-thinned", "nobound", "elapsed", observedOnly="true",
                         halfLifeSeconds=half_life, **{"lambda": 0})]
            # One job per checkpoint because sensitivity describes outputs, without time comparisons.
            for single in jobs:
                block(f"{SHORT[name]}--{single['setting']}", [single])
    else:
        parent = archived_input(HOUSEHOLD)
        parents[HOUSEHOLD] = parent
        if smoke:
            with Path(parent["path"]).open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.reader(stream)
                inputs[HOUSEHOLD] = write_input(work, HOUSEHOLD, next(reader), itertools.islice(reader, 360), parent["sha256"])
        else:
            inputs[HOUSEHOLD] = parent
        for session in range(1, 3 if smoke else 4):
            flip = rng.randrange(2)
            for rep in range(1, 2 if smoke else 5):
                order = ("growth", "window-utility")
                if (rep + flip) % 2:
                    order = tuple(reversed(order))
                block(f"session-{session}--pair-{rep}", [job(HOUSEHOLD, HOUSEHOLD, method, "fixed-task")
                                                         for method in order], session)
    if phase == "policy":
        rng.shuffle(blocks)
        blocks.sort(key=lambda item: item["jobs"][0]["setting"] != "pilot")
    large_heap = not smoke and phase != "sensitivity"
    return dict(created_utc=now(), inputs=inputs, parents=parents, blocks=blocks, coverage=coverage,
                warmups=0 if smoke else (5 if phase == "household" else 2),
                heap=["-Xms256m", "-Xmx2g"] if large_heap else ["-Xms64m", "-Xmx512m"],
                cache_budget=(256 if large_heap else 64) * 2**20, available_ram_gib=3.5 if large_heap else 1,
                threshold_visit_drop=PILOT_VISIT_DROP,
                timeout_seconds=3600, seed=SEED, tie_seeds=list(TIE_SEEDS))


def validate_inputs(plan):
    for item in (*plan["parents"].values(), *plan["inputs"].values()):
        path = Path(item["path"])
        if sha256(path) != item["sha256"]:
            raise ValueError(f"Frozen input changed: {path}. Restore recorded bytes or use a new campaign.")


def load_runs(folder):
    return {p.name: (read_json(p / "result.json"), p / "patterns.csv") for p in sorted(folder.iterdir()) if p.is_dir()}


def matched(runs):
    first, second = (path for _, path in runs.values())
    return compare_patterns(first, second)


def policy_decisions(out, plan):
    decisions = {}
    for item in plan["blocks"]:
        key = item["key"]
        if not key.endswith("--pilot-1"):
            continue
        folder = checkpoint(out, key)
        runs = load_runs(folder)
        pilot = {row["method"]: row for row, _ in runs.values()}
        cached, no = pilot["growth"], pilot["nobound"]
        nodes = int(no["metrics"]["nodes_visited"])
        drop = 1 - int(cached["metrics"]["nodes_visited"]) / nodes if nodes else 0
        n = plan["inputs"][cached["dataset"].removesuffix("-pilot") + "-evaluation"]["n"]
        estimate = 8 * (int(cached["metrics"]["max_len"]) - 1) * n
        choice = "growth" if drop >= plan["threshold_visit_drop"] and estimate <= plan["cache_budget"] and cached["jvm"]["cache_used"] == "true" else "nobound"
        decisions[key.removesuffix("--pilot-1")] = dict(chosen_method=choice, pilot_visit_drop=drop,
            estimated_cache_bytes=estimate, pilot_checkpoint_sha256=sha256(out / "checkpoints" / f"{key}.json"))
    path = out / "policy_decisions.json"
    if path.exists() and read_json(path)["decisions"] != decisions:
        raise ValueError(f"Locked policy decisions differ from the pilot checkpoints: {path}")
    if not path.exists():
        publish(path, dict(sealed_utc=now(), decisions=decisions))
    return decisions


def run_blocks(out, plan, phase, pending):
    if not pending:
        return
    bin_dir = Path(plan["identity"]["javac"]).parent
    os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
    build_dir = out / "work" / uuid4().hex
    build_dir.mkdir(parents=True)
    classes = build(build_dir)
    configuration = dict(plan, java=plan["identity"]["java"], phase=phase)
    invocation = uuid4().hex
    decisions_sealed = False
    for item in pending:
        key, jobs = item["key"], item["jobs"]
        if phase == "policy" and jobs[0]["role"] == "measured" and not decisions_sealed:
            policy_decisions(out, plan)
            decisions_sealed = True
        if psutil.virtual_memory().available < plan["available_ram_gib"] * 2**30:
            raise ValueError(f"Need {plan['available_ram_gib']} GiB available RAM before a block. Free memory and resume the same plan.")
        folder = attempt(out, key)
        print(f"Running {key}: {folder}", flush=True)
        for job in jobs:
            result = execute(job, configuration, classes, folder / job["id"], key, invocation)
            if result["status"] != "OK":
                raise RuntimeError(f"JVM {result['status']}: {folder / job['id'] / 'stderr.log'}")
            if phase == "household" and job["method"] == "growth" and result["jvm"]["cache_used"] != "true":
                raise ValueError(f"Expected cached growth in {folder}")
        if len(jobs) == 2:
            status = matched(load_runs(folder))
            if status != "PASS":
                raise ValueError(f"Same-task outputs differ ({status}): {folder}")
        commit(out, key, folder)


def topk_overlap(left, right):
    a, b = ({row["pattern"]: i for i, row in enumerate(read_csv(p), 1)} for p in (left, right))
    common = a.keys() & b.keys()
    return dict(reference_size=len(a), alternative_size=len(b), common=len(common),
                jaccard=len(common) / len(a.keys() | b.keys()) if a or b else None,
                mean_abs_rank_shift=statistics.mean(abs(a[p] - b[p]) for p in common) if common else None)


def assess_policy(plan, pairs, decisions):
    rows = []
    for prefix, blocks in sorted(pairs.items()):
        pilot, results = blocks["pilot"], blocks["evaluation"]
        cached, no = (pilot[method] for method in ("growth", "nobound"))
        choice = decisions[prefix]["chosen_method"]
        estimate = decisions[prefix]["estimated_cache_bytes"]
        drop = decisions[prefix]["pilot_visit_drop"]
        for repetition, pair in enumerate(results, 1):
            growth, control, selected = (pair[m] for m in ("growth", "nobound", choice))
            if estimate <= plan["cache_budget"] and growth["jvm"]["cache_used"] != "true":
                raise ValueError(f"Declared cache budget disagrees with JVM: {prefix}")
            times = [float(r["metrics"]["runtime_ms"]) for r in (growth, control, selected)]
            slower_wall = selected["wall_seconds"] + cached["wall_seconds"] + no["wall_seconds"]
            rows.append(dict(condition=prefix, dataset=selected["source"], evaluation_repetition=repetition,
                             pilot_visit_drop=drop, estimated_cache_bytes=estimate, chosen_method=choice,
                             cached_used=growth["jvm"]["cache_used"], cached_ms=times[0], no_bound_ms=times[1],
                             selected_ms=times[2], no_bound_over_selected_mining=times[1] / times[2] if times[2] else None,
                             regret_ms=times[2] - min(times[:2]), selected_peak_rss_mib=selected["peak_rss_mib"],
                             pilot_pair_wall_seconds=cached["wall_seconds"] + no["wall_seconds"],
                             cached_wall_seconds=growth["wall_seconds"], no_bound_wall_seconds=control["wall_seconds"],
                             policy_one_job_wall_seconds=slower_wall,
                             no_bound_over_policy_one_job_wall=control["wall_seconds"] / slower_wall))
    return rows


def summarize_policy(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["condition"]].append(row)
    summary = []
    for condition, measured in sorted(groups.items()):
        first = measured[0]
        speed = [row["no_bound_over_selected_mining"] for row in measured if row["no_bound_over_selected_mining"] is not None]
        ratio, q25, q75 = quantiles(speed) if speed else [None] * 3
        net_saving = statistics.median(row["no_bound_wall_seconds"] -
            (row["cached_wall_seconds"] if first["chosen_method"] == "growth" else row["no_bound_wall_seconds"])
            for row in measured)
        summary.append(dict(condition=condition, dataset=first["dataset"], evaluated_pairs=len(measured),
            chosen_method=first["chosen_method"], pilot_visit_drop=first["pilot_visit_drop"],
            pilot_pair_wall_seconds=first["pilot_pair_wall_seconds"], no_bound_over_selected_mining_median=ratio,
            mining_ratio_q25=q25, mining_ratio_q75=q75,
            median_one_job_wall_ratio=statistics.median(row["no_bound_over_policy_one_job_wall"] for row in measured),
            median_regret_ms=statistics.median(row["regret_ms"] for row in measured),
            hypothetical_reuse_jobs_to_recover_pilot=math.ceil(first["pilot_pair_wall_seconds"] / net_saving)
            if net_saving > 0 else None))
    return summary


def report(out, plan, completed):
    phase = plan["identity"]["phase"]
    output_files = ["run_level.csv", "host_telemetry.csv"]
    rows, checks, telemetry = [], [], []
    pairs, by_session, sensitivity, references = (defaultdict(lambda: defaultdict(list)), defaultdict(list),
                                                  defaultdict(dict), {})
    for item, folder in completed:
        runs = load_runs(folder)
        if len(runs) == 2:
            checks.append(dict(block=item["key"], status=matched(runs)))
        for row, path in runs.values():
            key = (row["dataset"], row["method"], row["setting"], tuple(row["parameters"].items()))
            if key in references:
                checks.append(dict(block=item["key"], slot=row["id"], status=compare_patterns(references[key], path)))
            references.setdefault(key, path)
            rows.append(dict(flatten(row), declared_session=item["session"], output_directory=str(path.parent.relative_to(out))))
            telemetry.extend(dict(block=item["key"], slot=row["id"], when=loc, **row["host_" + loc]) for loc in ("before", "after"))
            if phase == "sensitivity":
                sensitivity[row["source"]][row["setting"]] = path
            elif phase == "household":
                by_session[item["session"], row["method"]].append(row)
        if phase == "policy":
            prefix, suffix = item["key"].rsplit("--", 1)
            stage = suffix.rsplit("-", 1)[0]
            pair = {row["method"]: row for row, _ in runs.values()}
            if stage == "pilot":
                pairs[prefix][stage] = pair
            else:
                pairs[prefix][stage].append(pair)
    atomic_rows(out / "run_level.csv", rows)
    atomic_rows(out / "host_telemetry.csv", telemetry)
    if checks:
        atomic_rows(out / "correctness.csv", checks)
        output_files.append("correctness.csv")
    if any(check["status"] != "PASS" for check in checks):
        raise ValueError("Same-task output disagreement. See correctness.csv")
    if phase == "policy":
        if not (out / "policy_decisions.json").is_file():
            raise ValueError("Missing policy decisions sealed before evaluation")
        validation = assess_policy(plan, pairs, policy_decisions(out, plan))
        atomic_rows(out / "policy_validation.csv", validation)
        atomic_rows(out / "policy_summary.csv", summarize_policy(validation))
        output_files.extend(("policy_decisions.json", "policy_validation.csv", "policy_summary.csv"))
    elif phase == "sensitivity":
        atomic_rows(out / "window_coverage.csv", plan["coverage"])
        atomic_rows(out / "topk_sensitivity.csv", [dict(dataset=dataset, reference=ref, alternative=alt,
                    **topk_overlap(variants[ref], variants[alt])) for dataset, variants in sensitivity.items()
                    for ref, alt in [("strict", f"ties-{seed}") for seed in TIE_SEEDS] + [("position", "elapsed")]])
        output_files.extend(("window_coverage.csv", "topk_sensitivity.csv"))
    else:
        summary = []
        for (session, method), data in sorted(by_session.items()):
            median, q25, q75 = quantiles([float(row["metrics"]["runtime_ms"]) for row in data])
            summary.append(dict(declared_session=session, method=method, jvms=len(data),
                                process_invocations=len({row["session"] for row in data}),
                                first_utc=min(row["started_utc"] for row in data), last_utc=max(row["ended_utc"] for row in data),
                                median_ms=median, q25_ms=q25, q75_ms=q75,
                                median_peak_rss_mib=statistics.median([row["peak_rss_mib"] for row in data])
                                if all(row["peak_rss_mib"] is not None for row in data) else None))
        atomic_rows(out / "household_session_summary.csv", summary)
        output_files.append("household_session_summary.csv")
    publish(out / "completion.json", dict(status="COMPLETE", phase=phase, profile=plan["identity"]["profile"],
                                          blocks=len(completed), jvms=len(rows), comparisons=len(checks),
                                          protocol_sha256=sha256(out / "protocol.json"),
                                          report_sha256={name: sha256(out / name) for name in output_files}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "run", "resume", "status", "report"))
    parser.add_argument("--phase", required=True, choices=("policy", "sensitivity", "household"))
    parser.add_argument("--profile", choices=("smoke", "full"), default="full")
    parser.add_argument("--outdir", type=Path, required=True)
    parser.add_argument("--session", type=int, choices=(1, 2, 3))
    args = parser.parse_args()
    if args.action in ("run", "resume") and (args.phase == "household") != (args.session is not None):
        parser.error("Use --session only when running/resuming Household, where it is required")
    if args.session is not None and (args.action not in ("run", "resume") or args.profile == "smoke" and args.session == 3):
        parser.error("Session is valid for run/resume only; smoke has sessions 1 and 2")
    out = args.outdir.resolve()
    try:
        if args.action != "plan" and not (out / "protocol.json").is_file():
            raise ValueError(f"Missing plan in {out}. Run plan first.")
        with exclusive(out):
            if args.action in ("plan", "run", "resume"):
                identity = fingerprint(args.phase, args.profile)
                plan = frozen_plan(out, identity, lambda: schedule(args, out, identity))
                validate_inputs(plan)
            else:
                plan = read_json(out / "protocol.json")
                if (plan["identity"]["phase"], plan["identity"]["profile"]) != (args.phase, args.profile):
                    raise ValueError("Phase or profile differs from the protocol")
            all_blocks = plan["blocks"]
            saved = [(item, checkpoint(out, item["key"])) for item in all_blocks]
            finished = [(item, folder) for item, folder in saved if folder is not None]
            pending = [item for item, folder in saved if folder is None and item["session"] == (args.session or 0)]
            print(f"{args.phase}/{args.profile}: {len(finished)}/{len(saved)} checkpoints. "
                  f"Planned JVMs: {sum(len(item['jobs']) for item in all_blocks)}", flush=True)
            if args.action in ("run", "resume"):
                run_blocks(out, plan, args.phase, pending)
                print(f"Committed {len(pending)} new checkpoints. Previously committed: {len(finished)}.", flush=True)
            elif args.action == "report":
                if len(finished) != len(saved):
                    raise ValueError("Finish all planned blocks before creating the final report")
                report(out, plan, finished)
            elif args.action == "status" and args.phase == "household":
                for session in sorted({item["session"] for item in all_blocks}):
                    counts = [folder is not None for item, folder in saved if item["session"] == session]
                    print(f"Session {session}: {sum(counts)}/{len(counts)}")
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(2, f"ERROR: {error}\n")


if __name__ == "__main__":
    main()
