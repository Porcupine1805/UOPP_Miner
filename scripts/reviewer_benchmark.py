"""Plan, run and summarize the reviewer follow-up, with one fresh JVM per slot."""

import argparse
import csv
import json
import math
import os
import platform
import random
import statistics
import subprocess
import time
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import psutil

from publication_benchmark import ROOT, java_executable, sha256, write_json
from reviewer_data import ORIGINAL, SPECS

BASE = {"minLen": 3, "maxLen": 8, "k": 100, "alpha": 0.5, "minUtility": 0, "minStability": 0}
SEED = 20261125
_, JENA, HOUSEHOLD = SPECS
TOY = "toy_uopp"


def now():
    return datetime.now(timezone.utc).isoformat()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def publish(path, record):
    tmp = path.with_name("." + path.name + "-" + uuid4().hex)
    write_json(tmp, record)
    tmp.replace(path)


@contextmanager
def exclusive(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / ".lock").open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"\0")
        lock.flush()
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def input_record(path, expected, n, seconds=0):
    actual = sha256(path)
    if expected and expected != actual:
        raise ValueError(f"Input hash mismatch: {path}")
    return dict(path=str(path), sha256=actual, n=n, interval_seconds=seconds)


def archived_input(name):
    path = ORIGINAL / (name + ".csv")
    p = read_json(path.with_suffix(".provenance.json"))
    return input_record(path, p["output_sha256"], p["output_rows"], p.get("interval_seconds", 0))


def design(args):
    smoke = args.profile == "smoke"
    rng = random.Random(SEED)
    inputs, blocks = {}, []
    indices = defaultdict(int)
    phase = args.phase

    def job(name, method, setting, rep, *, role="measured", **overrides):
        n = inputs[name]["n"]
        params = dict(BASE, minSupport=max(5, math.ceil(n / 10000)), **{"lambda": math.log(2) / n})
        if name == TOY:
            params.update(maxLen=5, minSupport=1, k=10, **{"lambda": 0})
        if smoke:
            params.update(maxLen=5, k=10)
        params.update(overrides)
        key = f"{name}__{setting}__{method}__r{rep:02d}__{role}"
        indices[key] += 1
        return dict(id=key + (f"__{indices[key]}" if indices[key] > 1 else ""),
                    dataset=name, method=method, setting=setting, repetition=rep, role=role, parameters=params)

    toy = ROOT / "data" / "toy_uopp.csv"
    if phase == "variability":
        inputs = {name: archived_input(name) for name in
                  [HOUSEHOLD, JENA, "household_voltage_energy_prefix_1000000"]} if not smoke else {
                      name: input_record(toy, None, 12) for name in
                      [HOUSEHOLD, JENA, "household_voltage_energy_prefix_1000000"]}
        repetitions = 2 if smoke else 20
        order = [(False, False), (True, True)] if smoke else [
            (flip, reverse_methods) for flip in (False, True) for reverse_methods in (False, True)
        ] * (repetitions // 4)
        rng.shuffle(order)
        for rep, (flip, reverse_methods) in enumerate(order, 1):
            block = []
            histories = [(JENA, "after-jena"), ("household_voltage_energy_prefix_1000000", "after-prefix")]
            if flip:
                histories.reverse()
            methods = ["growth", "window-utility"]
            if reverse_methods:
                methods.reverse()
            for prior, setting in histories:
                block.append(job(prior, "window-utility", setting, rep, role="conditioning"))
                block.extend(job(HOUSEHOLD, method, setting, rep) for method in methods)
            blocks.append(block)
    else:
        if phase == "model":
            timed = args.timed_data.resolve()
            for entry in read_json(timed / "manifest.json"):
                name = entry["dataset"]
                canonical = archived_input(name)
                if entry["canonical_sha256"] != canonical["sha256"] or (not smoke and entry["n"] != canonical["n"]):
                    raise ValueError(f"Wrong prepared data profile for {name}")
                inputs[name] = input_record(timed / (name + ".csv"), entry["output_sha256"],
                                            entry["n"], entry["interval_seconds"])
            if set(inputs) != set(SPECS):
                raise ValueError("Expected Beijing, Jena and Household timestamp inputs")
        elif not smoke:
            if phase == "tightness":
                # Diagnostic prefixes keep complete occurrence inventories manageable.
                diagnostic = args.timed_data.resolve()
                for entry in read_json(diagnostic / "manifest.json"):
                    name = entry["dataset"]
                    if entry["n"] != 10000 or entry["canonical_sha256"] != archived_input(name)["sha256"]:
                        raise ValueError("Tightness needs the verified 10,000-row prefixes")
                    inputs[name] = input_record(diagnostic / (name + ".csv"), entry["output_sha256"],
                                                entry["n"], entry["interval_seconds"])
                if set(inputs) != set(SPECS):
                    raise ValueError("Expected three source prefixes for tightness")
            else:
                inputs = {name: archived_input(name) for name in SPECS}
        inputs[TOY] = input_record(toy, None, 12)
        if not smoke and phase == "indexed":
            del inputs[TOY]
        repetitions = 1 if smoke or phase == "tightness" else 5
        for rep in range(1, repetitions + 1):
            for name, source in inputs.items():
                block = []
                if phase == "indexed":
                    block = [job(name, method, "base", rep) for method in
                             ["growth", "direct", "nobound", "indexed", "window-utility"]]
                elif phase == "tightness":
                    block = [job(name, "nobound", "inventory", rep, mode="threshold")]
                elif phase == "model":
                    # Suppress warmups/repetitions for the toy in the scientific matrix.
                    if name == TOY and rep > 1:
                        continue
                    for alpha in (0, 0.5, 1):
                        for scheme, minimum in (("b0", 1), ("b1", 1), ("b2", 3)):
                            block.append(job(name, "growth", f"{scheme}-a{alpha:g}", rep, alpha=alpha,
                                             minSupport=minimum, shortStability="single-gap" if scheme == "b1" else "zero"))
                        if name != TOY:
                            block.append(job(name, "growth", f"alpha-a{alpha:g}", rep, alpha=alpha))
                    if name != TOY:
                        half_life = source["n"] * source["interval_seconds"]
                        block.append(job(name, "growth", "matched-clock", rep,
                                         halfLifeSeconds=half_life, **{"lambda": 0}))
                        for days in (1, 7, 30):
                            block.append(job(name, "growth", f"elapsed-{days}d", rep,
                                             halfLifeSeconds=days * 86400, **{"lambda": 0}))
                        for label, ratio in (("quarter-n", 0.25), ("four-n", 4)):
                            block.append(job(name, "growth", f"position-{label}", rep,
                                             **{"lambda": math.log(2) / (ratio * source["n"])}))
                        block.append(job(name, "growth", "observed-only", rep, observedOnly="true"))
                rng.shuffle(block)
                blocks.append(block)
    return inputs, blocks


def configuration(args):
    inputs, blocks = design(args)
    java = java_executable()
    properties = subprocess.run([java, "-XshowSettings:properties", "-version"], capture_output=True,
                                text=True, check=True).stderr
    files = sorted((ROOT / "src").rglob("*.java"))
    files.extend(ROOT / "scripts" / name for name in
                 ["reviewer_benchmark.py", "reviewer_benchmark_report.py", "reviewer_data.py", "publication_benchmark.py"])
    source = {str(path.relative_to(ROOT)): sha256(path) for path in files}
    return dict(phase=args.phase, profile=args.profile, seed=SEED, inputs=inputs, blocks=blocks,
                heap=["-Xms256m", "-Xmx2g"] if args.profile == "full" else ["-Xms64m", "-Xmx512m"],
                warmups=0 if args.profile == "smoke" else (5 if args.phase == "variability" else 2),
                java=java, java_properties=properties, java_sha256=sha256(java), source=source,
                host=dict(name=platform.node(), os=platform.platform(), arch=platform.machine(),
                          processor=platform.processor(), cpus=psutil.cpu_count(),
                          ram_bytes=psutil.virtual_memory().total),
                timeout_seconds=3600, python=platform.python_version(), psutil=psutil.__version__,
                exclusions="Only failed JVM/artifact or invalid whole block; no timing outlier exclusion")


def historical_household():
    root = ROOT / "results" / "restart_all_20261016_01" / "performance"
    if not root.is_dir():
        return None
    history = {}
    for phase in ("core", "scale"):
        batch = root / phase / HOUSEHOLD / "base"
        aggregate = read_csv(batch / "report" / "aggregate.csv")
        history[phase] = dict(schedule_sha256=sha256(batch / "schedule.json"),
                              aggregate_sha256=sha256(batch / "report" / "aggregate.csv"),
                              measured=aggregate)
    return history


def build(folder):
    classes = folder / "classes"
    classes.mkdir()
    sources = folder / "sources.txt"
    sources.write_text("".join(f'"{p.as_posix()}"\n' for p in sorted((ROOT / "src").rglob("*.java"))),
                       encoding="utf-8")
    with (folder / "build.log").open("w", encoding="utf-8") as log:
        subprocess.run(["javac", "--release", "21", "-encoding", "UTF-8", "-d", str(classes), "@" + str(sources)],
                       cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    return classes


def host_telemetry():
    try:
        frequency = psutil.cpu_freq()
    except (OSError, NotImplementedError):
        frequency = None
    battery = psutil.sensors_battery()
    temperatures = psutil.sensors_temperatures() if hasattr(psutil, "sensors_temperatures") else {}
    return dict(available_ram_bytes=psutil.virtual_memory().available,
                cpu_percent=psutil.cpu_percent(),
                frequency_mhz=frequency.current if frequency else None,
                ac_connected=battery.power_plugged if battery else None,
                temperature_c=max((t.current for group in temperatures.values() for t in group), default=None))


def measure(command, folder, timeout):
    start = time.perf_counter()
    peak = samples = 0
    process_cpu = None
    threads = 0
    with (folder / "stdout.log").open("w", encoding="utf-8") as stdout, (folder / "stderr.log").open("w", encoding="utf-8") as stderr:
        with subprocess.Popen(command, cwd=ROOT, stdout=stdout, stderr=stderr) as jvm:
            process = psutil.Process(jvm.pid)
            deadline = start + timeout
            status = "OK"
            while True:
                try:
                    memory = process.memory_info()
                    peak = max(peak, getattr(memory, "peak_wset", memory.rss), memory.rss)
                    cpu = process.cpu_times()
                    process_cpu = cpu.user + cpu.system
                    threads = max(threads, process.num_threads())
                    samples += 1
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
                try:
                    code = jvm.wait(timeout=0.02)
                    break
                except subprocess.TimeoutExpired:
                    if time.perf_counter() >= deadline:
                        jvm.kill()
                        code = jvm.wait()
                        status = "TIMEOUT"
                        break
    if code and status == "OK":
        status = "FAILED"
    return dict(status=status, exit_code=code, wall_seconds=time.perf_counter() - start,
                peak_rss_mib=peak / 2**20 if samples else None, rss_samples=samples,
                rss_method="sampled Windows peak working set" if os.name == "nt" else "sampled process RSS",
                sampled_process_cpu_seconds=process_cpu, sampled_peak_threads=threads)


def execute(job, cfg, classes, folder, block, session):
    folder.mkdir()
    patterns = folder / "patterns.csv"
    metrics = folder / "metrics.csv"
    start = now()
    cmd = [cfg["java"], *cfg["heap"], "-cp", str(classes), "org.uopp.cli.Main",
           "--input", cfg["inputs"][job["dataset"]]["path"], "--utility", "external",
           "--miner", "growth" if job["method"] == "direct" else job["method"],
           "--boundCache", str(job["method"] == "growth").lower(),
           "--warmups", str(0 if job["dataset"] == TOY else cfg["warmups"]), "--telemetry", "true",
           "--out", str(patterns), "--summary", str(metrics)]
    cmd.extend(item for key, value in job["parameters"].items() for item in ("--" + key, str(value)))
    publish(folder / "command.json", cmd)
    before = host_telemetry()
    measurement = measure(cmd, folder, cfg["timeout_seconds"])
    record = dict(job, block=block, session=session, started_utc=start, ended_utc=now(),
                  host_before=before, host_after=host_telemetry(), **measurement)
    if record["status"] == "OK":
        rows = read_csv(metrics)
        if len(rows) != 1 or not patterns.is_file():
            raise ValueError(f"Incomplete Java output: {folder}")
        record["metrics"] = rows[0]
        if int(rows[0]["n"]) != cfg["inputs"][job["dataset"]]["n"]:
            raise ValueError(f"Unexpected series length: {folder}")
        line, = (line for line in (folder / "stdout.log").read_text(encoding="utf-8").splitlines()
                 if line.startswith("telemetry "))
        record["jvm"] = dict(field.split("=") for field in line.split()[1:])
        if (cfg["phase"] == "variability" and job["role"] == "measured"
                and job["method"] == "growth" and record["jvm"]["cache_used"] != "true"):
            raise ValueError(f"Cache budget disabled cached growth: {folder}")
        record["hashes"] = {path.name: sha256(path) for path in (patterns, metrics, folder / "stdout.log", folder / "stderr.log")}
    publish(folder / "result.json", record)
    return record


def completed(out, index, block):
    marker = out / "blocks" / f"{index:04d}.json"
    if not marker.is_file():
        return None
    entries = read_json(marker)
    if len(entries) != len(block):
        raise ValueError(f"Invalid completion record {marker}")
    result = []
    for expected, rel in zip(block, entries, strict=True):
        folder = (out / rel).resolve()
        if not folder.is_relative_to(out / "attempts"):
            raise ValueError(f"Attempt directory outside campaign: {folder}")
        row = read_json(folder / "result.json")
        if row["id"] != expected["id"] or row["status"] != "OK":
            raise ValueError(f"Unexpected completed run: {folder}")
        for name, digest in row["hashes"].items():
            if sha256(folder / name) != digest:
                raise ValueError(f"Completed artifact changed: {folder / name}")
        result.append((row, folder / "patterns.csv"))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["plan", "run", "report"])
    parser.add_argument("--phase", choices=["variability", "model", "indexed", "tightness"], required=True)
    parser.add_argument("--profile", choices=["full", "smoke"], default="full")
    parser.add_argument("--outdir", type=Path, required=True)
    parser.add_argument("--timed-data", type=Path, default=Path("results/reviewer_followup_20261125/timed_data"))
    args = parser.parse_args()
    out = args.outdir.resolve()
    if out.is_relative_to(ROOT / "results" / "restart_all_20261016_01"):
        parser.error("Choose a separate follow-up output directory")
    with exclusive(out):
        manifest = out / "protocol.json"
        if args.action == "report":
            cfg = read_json(manifest)
            if cfg["phase"] != args.phase:
                parser.error("Phase differs from the saved protocol")
        else:
            cfg = configuration(args)
            if manifest.exists() and read_json(manifest) != cfg:
                parser.error("Frozen input, source, environment or options changed. Use a new campaign.")
            if not manifest.exists():
                publish(out / "run_order.json", [[job["id"] for job in block] for block in cfg["blocks"]])
                (out / "jvm_flags.txt").write_text(" ".join(cfg["heap"]) + "\n" + cfg["java_properties"], encoding="utf-8")
                if cfg["phase"] == "variability":
                    source = cfg["inputs"][HOUSEHOLD]
                    (out / "household_sha256.txt").write_text(source["sha256"] + "\n", encoding="ascii")
                    if args.profile == "full":
                        publish(out / "historical_household.json", historical_household())
                publish(manifest, cfg)
        slots = [job for block in cfg["blocks"] for job in block]
        print(f"{cfg['phase']} ({cfg['profile']}): {sum(j['role'] == 'measured' for j in slots)} measuring JVMs, "
              f"{sum(j['role'] != 'measured' for j in slots)} conditioning JVMs", flush=True)
        if args.action == "plan":
            return
        (out / "blocks").mkdir(exist_ok=True)
        selected = []
        session = uuid4().hex[:16]
        classes = None
        for index, block in enumerate(cfg["blocks"], 1):
            existing = completed(out, index, block)
            if existing:
                selected.extend(existing)
                continue
            if args.action == "report":
                raise ValueError(f"Block {index} is incomplete")
            ram_min = (3.5 if cfg["profile"] == "full" else 0.75) * 2**30
            if psutil.virtual_memory().available < ram_min:
                raise RuntimeError(f"Insufficient available RAM before block {index}: require {ram_min / 2**30:g} GiB")
            if classes is None:
                session_folder = out / "sessions" / session
                session_folder.mkdir(parents=True)
                if os.name == "nt":
                    power = subprocess.run(["powercfg", "/GetActiveScheme"], text=True, errors="replace",
                                           capture_output=True, check=False)
                    (session_folder / "power_scheme.txt").write_text(power.stdout + power.stderr, encoding="utf-8")
                classes = build(session_folder)
            folder = out / "attempts" / f"{index:04d}" / session
            folder.mkdir(parents=True)
            entries = []
            for slot, job in enumerate(block, 1):
                print(f"Block {index}/{len(cfg['blocks'])}: {job['id']}", flush=True)
                attempt = folder / f"{slot:02d}"
                row = execute(job, cfg, classes, attempt, index, session)
                if row["status"] != "OK":
                    raise RuntimeError(f"{row['status']}: {attempt}. Repeat the run command to retry this block.")
                entries.append(str(attempt.relative_to(out)))
            publish(out / "blocks" / f"{index:04d}.json", entries)
            selected.extend(completed(out, index, block))
        from reviewer_benchmark_report import report
        report(out, cfg, selected)


if __name__ == "__main__":
    main()
