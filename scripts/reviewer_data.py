"""Recover verified timestamps and observation masks for matched reviewer comparisons."""

import argparse
import csv
import itertools
import json
import math
from datetime import datetime
from pathlib import Path

from publication_benchmark import ROOT, sha256, write_json

ORIGINAL = ROOT / "data" / "large_publication"
RAW = ROOT / "data" / "raw"
SPECS = {
    "beijing_temperature_exposure": ("beijing_pm25.csv", ",", "TEMP", "pm2.5", 3600),
    "jena_temperature_humidity_observed": ("jena_climate_2009_2016.csv", ",", "T (degC)", "rh (%)", 600),
    "household_voltage_energy": ("household_power_consumption.txt", ";", "Voltage", "Global_active_power", 60),
}


def number(value):
    if value.strip() in {"", "?", "NA"}:
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def timestamp(row):
    if "year" in row:
        return datetime(*(int(row[key]) for key in ("year", "month", "day", "hour")))
    if "Date Time" in row:
        return datetime.strptime(row["Date Time"], "%d.%m.%Y %H:%M:%S")
    day, month, year = (int(x) for x in row["Date"].split("/"))
    return datetime(year, month, day, *map(int, row["Time"].split(":")))


def prepare(name, out, limit):
    raw_name, delimiter, value_column, utility_column, step = SPECS[name]
    raw, source = RAW / raw_name, ORIGINAL / (name + ".csv")
    provenance_path = source.with_suffix(".provenance.json")
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    raw_hash, source_hash = sha256(raw), sha256(source)
    if (raw_hash, source_hash) != (provenance["source_sha256"], provenance["output_sha256"]):
        raise ValueError(f"Input hash differs from provenance for {name}")
    first_index = provenance["source_start_row_1based"] - 1
    count = min(limit, provenance["output_rows"]) if limit else provenance["output_rows"]
    output = out / source.name
    observed_count = 0
    first = previous = None
    with raw.open(newline="", encoding="utf-8-sig") as rf, source.open(newline="") as sf, output.open("x", newline="") as dest:
        raw_rows = itertools.islice(csv.DictReader(rf, delimiter=delimiter), first_index, first_index + count)
        prepared_rows = itertools.islice(csv.DictReader(sf), count)
        writer = csv.writer(dest)
        writer.writerow(["value", "utility", "time_seconds", "observed"])
        for index, (row, prepared) in enumerate(zip(raw_rows, prepared_rows, strict=True), 1):
            t = timestamp(row)
            first = first or t
            age = int((t - first).total_seconds())
            if previous is not None and age - previous != step:
                raise ValueError(f"{name} row {index} breaks the validated regular grid")
            previous = age
            value, utility = number(row[value_column]), number(row[utility_column])
            if utility is not None and name.startswith("household"):
                utility *= 1000 / 60
            for key, original in (("value", value), ("utility", utility)):
                if original is not None and not math.isclose(original, float(prepared[key]), rel_tol=1e-11, abs_tol=1e-11):
                    raise ValueError(f"{name} row {index} does not align for {key}")
            observed = value is not None and utility is not None
            observed_count += observed
            writer.writerow([prepared["value"], prepared["utility"], age, int(observed)])
        if previous != (count - 1) * step:
            raise ValueError(f"Wrong length for {name}")
    return dict(dataset=name, n=count, observed=observed_count, interval_seconds=step,
                first_time=first.isoformat(), raw_sha256=raw_hash, canonical_sha256=source_hash,
                output_sha256=sha256(output), time_basis="source calendar grid, elapsed seconds from first row")


def tie_coverage(timed, output):
    import numpy as np

    with output.open("x", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(("dataset", "policy", "length", "all_windows", "eligible_windows",
                         "excluded_missing_windows", "tie_windows", "valid_strict_windows", "tie_fraction_of_eligible"))
        manifest = json.loads((timed / "manifest.json").read_text(encoding="utf-8"))
        for entry in manifest:
            name, n = entry["dataset"], entry["n"]
            path = timed / (name + ".csv")
            if sha256(path) != entry["output_sha256"]:
                raise ValueError(f"Prepared data changed: {path}")
            values, observed = np.loadtxt(path, delimiter=",", skiprows=1, usecols=(0, 3), unpack=True)
            missing = np.r_[0, np.cumsum(observed == 0)]
            tied = np.zeros(n, dtype=bool)
            for m in range(2, min(10, n) + 1):
                total = n - m + 1
                tied = tied[:total]
                last = values[m - 1:]
                for offset in range(m - 1):
                    tied |= values[offset:offset + total] == last
                if m < 3:
                    continue
                mask = missing[m:] == missing[:-m]
                for policy, eligible, ties in (("all", total, np.count_nonzero(tied)),
                                               ("observed-only", np.count_nonzero(mask), np.count_nonzero(tied & mask))):
                    writer.writerow((name, policy, m, total, eligible, total - eligible, ties,
                                     eligible - ties, ties / eligible if eligible else ""))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument("--outdir", type=Path)
    destination.add_argument("--ties", type=Path, help="Write strict tie/coverage CSV from --timed-data")
    parser.add_argument("--timed-data", type=Path)
    parser.add_argument("--limit", type=int, default=0, help="Verified prefixes for smoke only")
    args = parser.parse_args()
    if args.ties:
        if args.timed_data is None:
            parser.error("--ties requires --timed-data")
        tie_coverage(args.timed_data, args.ties)
        return
    if args.limit and args.limit < 12:
        parser.error("--limit must be at least 12")
    args.outdir.mkdir(parents=True)
    write_json(args.outdir / "manifest.json", [prepare(name, args.outdir, args.limit) for name in SPECS])


if __name__ == "__main__":
    main()
