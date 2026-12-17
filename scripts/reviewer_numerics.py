"""Compare the Java binary64 engine against independent Decimal computations and trace its actual pruning."""

import argparse
import csv
import json
import math
import random
import subprocess
import sys
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from pathlib import Path

from publication_benchmark import ROOT, java_executable, sha256, write_json
from reviewer_benchmark import build

SEED = 20261125
PRECISION = 100
CLASSES = ("integer-ties", "zeros", "huge", "tiny", "mixed-scales", "decay-underflow",
           "parse-collisions", "gap-moments")


def code(values):
    ranks = {x: i for i, x in enumerate(sorted(values), 1)}
    return tuple(ranks[x] for x in values) if len(ranks) == len(values) else None


def normalize(pattern):
    return "-".join(map(str, pattern))


def inventory(x, u, maximum, alpha, decay):
    occurrences = defaultdict(list)
    n = len(x)
    weights = [(-decay * age).exp() for age in reversed(range(n))]
    contributions = [[weights[s + length - 1] * (sum(u[s:s + length]) / length)
                      for length in range(2, min(maximum, n - s) + 1)] for s in range(n - 1)]
    for length in range(2, maximum + 1):
        for s in range(n - length + 1):
            p = code(x[s:s + length])
            if p is not None:
                occurrences[p].append(s)
    rows = {}
    for pattern, starts in occurrences.items():
        m = len(pattern)
        gaps = [b - a for a, b in zip(starts, starts[1:])]
        stability = Decimal(0)
        if len(gaps) >= 2:
            moment = len(gaps) * sum(g * g for g in gaps) - sum(gaps) ** 2
            stability = 1 / (1 + Decimal(moment).sqrt() / sum(gaps))
        utility = sum(contributions[s][m - 2] for s in starts)
        bound = sum(max(contributions[s][m - 2:]) for s in starts)
        score = utility * (alpha + (1 - alpha) * stability)
        rows[pattern] = (starts, utility, stability, score, bound)
    return rows


def fixture(index, rng):
    category = CLASSES[index % len(CLASSES)]
    n = 80 if category == "gap-moments" else rng.randint(8, 26)
    x = [str(rng.randrange(15)) for _ in range(n)]
    u = [str(rng.randrange(8)) for _ in range(n)]
    if category == "zeros":
        u = ["0"] * n
    elif category == "huge":
        u = [f"{rng.randrange(8)}e290" for _ in range(n)]
    elif category == "tiny":
        u = [f"{rng.randrange(50)}e-324" for _ in range(n)]
    elif category == "mixed-scales":
        u = [rng.choice(["0", "5e-324", "1e-200", "1e200", "1.0000000000000002e200"]) for _ in range(n)]
    elif category == "parse-collisions":
        x = [f"1.000000000000000{rng.randrange(10):03}" for _ in range(n)]
        x[::3] = ["2"] * len(x[::3])
    elif category == "gap-moments":
        x = [str(i % rng.choice((3, 7, 11))) for i in range(n)]
    alpha = rng.choice((0.0, 0.5, 1.0))
    decay = 800 / n if category == "decay-underflow" else rng.choice((0, 1e-19, math.log(2) / n, 0.17))
    maximum, k, support = rng.choice((3, 4, 5)), rng.choice((1, 2, 5, 20)), rng.choice((1, 2, 3))
    stability = rng.choice((0.0, 0.0, 0.5, 1.0))
    return category, x, u, maximum, alpha, decay, k, support, stability


def decision_result(rows, k, support, minimum, stability):
    allowed = [p for p, (starts, u, b, _, _) in rows.items()
               if len(starts) >= support and u >= minimum and b >= stability]
    return {"THRESHOLD": ",".join(normalize(p) for p in sorted(allowed)),
            "TOPK": ",".join(normalize(p) for p in sorted(allowed, key=lambda p: (rows[p][3].copy_negate(),
                                                                                -len(rows[p][0]), p))[:k])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir", type=Path, required=True)
    parser.add_argument("--fixtures", type=int, default=2048)
    args = parser.parse_args()
    if args.fixtures < len(CLASSES):
        parser.error(f"Use at least {len(CLASSES)} fixtures")
    out = args.outdir.resolve()
    out.mkdir(parents=True)
    classes = build(out)
    java = java_executable()
    command = [java, "-Xmx768m", "-cp", str(classes), "org.uopp.test.ReviewerNumericsBatch"]
    rng = random.Random(SEED)
    mismatch, checks = Counter(), Counter()
    decision_directions = Counter()
    ranking_fixtures = set()
    fixtures = out / "fixtures.tsv"
    mismatch_file = out / "mismatch.csv"
    with localcontext() as ctx, fixtures.open("w", encoding="ascii", newline="") as test_inputs:
        ctx.prec = PRECISION
        for i in range(args.fixtures):
            cat, x, u, maximum, alpha, decay, k, support, stability = fixture(i, rng)
            xs, us = list(map(float, x)), [Decimal.from_float(float(value)) for value in u]
            rows = inventory(xs, us, maximum, Decimal.from_float(alpha), Decimal.from_float(decay))
            pivot = float(rng.choice(list(rows.values()))[1]) if rows else 0.0
            threshold = max(0.0, rng.choice((0.0, pivot, math.nextafter(pivot, math.inf),
                                             math.nextafter(pivot, -math.inf))))
            test_inputs.write("\t".join(map(str, (f"{cat}:{i:04}", ",".join(x), ",".join(u),
                                                    maximum, alpha, decay, k, support, threshold, stability))) + "\n")
    with fixtures.open(encoding="ascii") as stdin, (out / "java_output.tsv").open("w", encoding="ascii") as stdout, (out / "java_stderr.log").open("w", encoding="utf-8") as stderr:
        subprocess.run(command, cwd=ROOT, stdin=stdin, stdout=stdout, stderr=stderr, check=True)
    with (out / "java_output.tsv").open(encoding="ascii") as actual, fixtures.open(encoding="ascii") as fixture_rows, mismatch_file.open("w", newline="", encoding="utf-8") as file, localcontext() as ctx:
        ctx.prec = PRECISION
        writer = csv.writer(file)
        writer.writerow(("input_id", "category", "alpha", "lambda", "k", "min_support",
                         "min_utility", "min_stability", "kind", "mode", "method", "pattern",
                         "binary64", "decimal_reference", "signed_gap"))
        for fixture_line in fixture_rows:
            values = fixture_line.rstrip("\n").split("\t")
            ident, sx, su, sm, sa, sd, sk, ss, st, sb = values
            cat = ident.split(":")[0]
            x = [float(v) for v in sx.split(",")]
            u = [Decimal.from_float(float(v)) for v in su.split(",")]
            alpha, decay, threshold, stability = (Decimal.from_float(float(v)) for v in (sa, sd, st, sb))
            reference = inventory(x, u, int(sm), alpha, decay)
            reference_by_code = {normalize(p): stats for p, stats in reference.items()}

            def diff(kind, observed, expected, *, mode="", method="", pattern="", gap=""):
                mismatch[cat, kind] += 1
                writer.writerow((ident, cat, sa, sd, sk, ss, st, sb, kind, mode, method, pattern, observed, expected, gap))

            if cat == "parse-collisions":
                decimal_rank = inventory([Decimal(v) for v in sx.split(",")], u, int(sm), alpha, decay)
                checks[cat, "decimal_parse_rank"] += 1
                if decimal_rank.keys() != reference.keys():
                    diff("decimal_parse_rank", len(reference), len(decimal_rank))
            expected = decision_result(reference, int(sk), int(ss), threshold, stability)
            observed_results, seen = {}, set()
            for line in actual:
                tag, *fields = line.removesuffix("\n").split("\t")
                if tag == "END":
                    if fields != [ident]:
                        raise ValueError(f"Java output is out of sequence: {ident}, {fields}")
                    break
                if tag == "I":
                    p, starts, *stats = fields
                    seen.add(p)
                    checks[cat, "occurrences"] += 1
                    ref = reference_by_code.get(p)
                    if not ref or starts != ",".join(map(str, ref[0])):
                        diff("occurrences", starts, ref[0] if ref else "", pattern=p)
                    if ref:
                        for label, binary, high in zip(("F", "B", "Q", "RUOB"), stats, ref[1:], strict=True):
                            value = float(binary)
                            checks[cat, label] += 1
                            if not math.isclose(value, float(high), rel_tol=1e-12, abs_tol=0.0):
                                diff(label, binary, high, pattern=p, gap=Decimal.from_float(value) - high)
                elif tag == "R":
                    mode, method, ranking = fields
                    observed_results[mode, method] = ranking
                    checks[cat, "high_precision_ranking"] += 1
                    if expected[mode] != ranking:
                        ranking_fixtures.add(ident)
                        q = [reference_by_code[p][3] for p in ranking.split(",") if p in reference_by_code]
                        target_q = [reference_by_code[p][3] for p in expected[mode].split(",") if p]
                        gap = min(q) - min(target_q) if q and target_q and mode == "TOPK" else ""
                        diff("high_precision_ranking", ranking, expected[mode], mode=mode, method=method, gap=gap)
                elif tag == "P":
                    mode, method, p, bound, cutoff, pruned = fields
                    high = reference_by_code[p][4]
                    cutoff_exact = Decimal.from_float(float(cutoff))
                    checks[cat, "prune_at_binary64_cutoff"] += 1
                    if (pruned == "true") != (high < cutoff_exact):
                        decision_directions["pruned_only_by_java" if pruned == "true" else "kept_only_by_java"] += 1
                        diff("prune_at_binary64_cutoff", f"{pruned} (RUOB {bound}, cutoff {cutoff})",
                             high < cutoff_exact, mode=mode, method=method, pattern=p, gap=high - cutoff_exact)
                else:
                    raise ValueError(f"Unexpected Java output: {line}")
            else:
                raise ValueError(f"Missing END for {ident}")
            for p in reference_by_code.keys() - seen:
                diff("occurrences", "", reference_by_code[p][0], pattern=p)
            for mode in expected:
                for method in ("direct", "cached"):
                    checks[cat, "binary64_pruning_parity"] += 1
                    if observed_results[mode, method] != observed_results[mode, "nobound"]:
                        diff("binary64_pruning_parity", observed_results[mode, method],
                             observed_results[mode, "nobound"], mode=mode, method=method)
        if actual.readline():
            raise ValueError("Extra output after last fixture")
    with (out / "mismatch_breakdown.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(("category", "check", "checks", "mismatches"))
        writer.writerows((cat, name, count, mismatch[cat, name]) for (cat, name), count in sorted(checks.items()))
    parity_failures = sum(n for (_, kind), n in mismatch.items() if kind in {"binary64_pruning_parity", "occurrences"})
    write_json(out / "summary.json", dict(fixtures=args.fixtures, precision_decimal_digits=PRECISION, seed=SEED,
                                          checks=sum(checks.values()), mismatches=sum(mismatch.values()),
                                          fixtures_with_ranking_differences=len(ranking_fixtures),
                                          prune_decision_differences=dict(kept_only_by_java=decision_directions["kept_only_by_java"],
                                                                          pruned_only_by_java=decision_directions["pruned_only_by_java"]),
                                          engine_parity_failures=parity_failures, java=command, python=sys.version,
                                          fixture_sha256=sha256(fixtures), auditor_sha256=sha256(Path(__file__)),
                                          java_sources={str(p.relative_to(ROOT)): sha256(p) for p in sorted((ROOT / "src").rglob("*.java"))},
                                          reference="Decimal exp, sqrt and summation on exact parsed binary64 inputs; numerical reference, not interval-certified"))
    print(f"{args.fixtures} fixtures: {sum(checks.values())} checks, {sum(mismatch.values())} Decimal-reference differences, {parity_failures} engine parity failures")
    if parity_failures:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
