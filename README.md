# UOPP-Miner reproducibility artifact

Companion code and experimental evidence for **Utility-Aware Order-Preserving Pattern Mining in Time Series with a Safe Right-Extension Bound**, manuscript VJSTE-2026-0092. Artifact date 14 December 2026.

- [Reviewer 1 and the worked example](docs/REVIEWER_1.md)
- [Official data downloads and dataset fingerprints](docs/DATA_SOURCES.md)
- [Recorded results and their scope](evidence/README.md)

## Verify and run the D12 example

Run the following commands from this directory. The example uses JDK 21 or later and the included `data/toy_uopp.csv`. Python 3.11 or later can verify the files. The Python experiments below were run with Python 3.13.3 and the package versions in `requirements.txt`.

```text
python -X utf8 scripts/check_artifact.py
```

On Windows, build and run the Java regression suite.

```powershell
.\run_tests.bat
```

On Linux or macOS, run `bash build.sh` to build the Java code. After building, use the same Java command on either platform.

```text
java -cp build/classes org.uopp.cli.Main --input data/toy_uopp.csv --miner growth --mode topk --minLen 3 --maxLen 5 --alpha 0.5 --lambda 0 --k 2 --out results/d12/topk.csv --summary results/d12/metrics.csv
```

The two patterns are `3-2-1` and `4-3-2-1`, with scores 41.6 and 12.75. Compare `results/d12/topk.csv` with [the recorded output](evidence/november/d12/topk.csv). The timing field in the separate metrics file depends on the machine.

## Reproduce the alpha comparison

Install the Python dependencies in an environment for this artifact. Build the three mining inputs from the official sources, then create the timed inputs for the full model block. This block includes the alpha sweep at 0, 0.5 and 1 as well as other prespecified model variants. The commands use a fresh results directory on the reviewer's machine. On Windows, extract the artifact to a short path. The full benchmark runner checks for 3.5 GiB of available RAM before each block.

```text
python -m pip install -r requirements.txt
python -X utf8 scripts/fetch_inputs.py mining
python -X utf8 scripts/prepare_large_publication.py --raw-dir data/raw --outdir data/large_publication
python -X utf8 scripts/reviewer_data.py --outdir results/reviewer_followup_20261125/timed_data
python -X utf8 scripts/reviewer_benchmark.py plan --phase model --outdir results/reproduction/model
python -X utf8 scripts/reviewer_benchmark.py run --phase model --outdir results/reproduction/model
python -X utf8 scripts/reviewer_benchmark.py report --phase model --outdir results/reproduction/model
```

The timed-input preparation command is for the first run only. The benchmark reuses verified completed blocks when the same `run` command is repeated against its existing plan. A different host uses a fresh plan. The recorded original experiment schedules and their measured results are distributed for inspection in `evidence/`. The packaged runner uses the resolved project root to locate files when fingerprinting a fresh plan, including on Windows systems with shortened path aliases. Absolute timings and process peak RSS can differ across systems. The alpha rows have settings `alpha-a0`, `alpha-a0.5`, `alpha-a1`. See the `.csv` files in [the model results](evidence/november/model/) and [the alpha figure](evidence/figures/alpha_sensitivity.pdf).

## Other supplied experiment entry points

- `scripts/reviewer_benchmark.py` provides `indexed`, `model`, `tightness` and `variability` phases. Use `--help` for the phase, profile and timed-input options. To rerun the `tightness` phase, use the reviewer data command with `--limit 10000` and point the benchmark to that timed-input directory using `--timed-data`.
- `scripts/reviewer_dec_benchmark.py` provides `policy`, `sensitivity` and `household` phases, with `plan`, `run`, `status`, `resume` and `report`. The Household phase requires an explicit session index while running. The sensitivity phase uses the timed inputs created above.
- `scripts/reviewer_numerics.py --outdir results/reproduction/numerics --fixtures 2048` runs the finite binary64 audit. `completion_20261016/audit_exact_rational.py --outdir results/reproduction/exact` runs the restricted rational oracle.
- For Appliances, first run `python -X utf8 scripts/fetch_inputs.py appliances`. Then use `scripts/reviewer_outcome.py register --input data/raw/energydata_complete.csv --outdir results/reproduction/appliances_plan`, followed by `scripts/reviewer_outcome.py evaluate --registration results/reproduction/appliances_plan/registration.json --outdir results/reproduction/appliances_eval`. Prepend `python -X utf8` when launching the scripts. The register and evaluate commands use separate folders.
- For REFIT, run `python -X utf8 scripts/reviewer_dec_refit_continue.py --outdir results/reproduction/refit --rawdir data/raw/refit_5063428`. It recovers incomplete downloads, runs the registered evaluation and uses existing checkpoints on resume. House 1 was recorded as unevaluable in the supplied result because the locked test split contained zero positive events. Houses 2 and 3 have measured results.

For the native author repository discussed in the manuscript, see [Pattern-Mining](https://github.com/wuc567/Pattern-Mining). The deposited source and execution commands cover the proposed Java miner and the project's internal comparators. The historical author-derived benchmark is identified separately in the evidence table.

## Citation and terms

Cite the manuscript title above and the persistent link or DOI assigned to this artifact by its depositor. Cite the original datasets using [their source records](docs/DATA_SOURCES.md). Those records describe their respective terms. This artifact does not assign a new software license on behalf of its authors.
