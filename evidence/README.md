# Recorded experimental evidence

| Folder | Contents |
|---|---|
| `historical/` | Main timing and ablation tables, objective quality, the separate author-derived benchmark, and the original Household application result when available. |
| `november/` | Alpha and model-sensitivity results, baseline comparisons, RUOB tightness, numerical audit, and the Appliances evaluation. |
| `december/` | Prespecified policy validation, ties/clock comparison, same-evening Household measurements and REFIT. |
| `figures/` and `d12_trace.csv` | Alpha comparison figure and the worked example. |

Timing data identify the run conditions and observed performance of the measured implementations. Original protocols are represented by portable parameter records with working paths and machine names omitted. These records describe the experiments. Use the supplied entry points to create a fresh executable plan and checkpoints on a different machine.

For REFIT, consult `december/refit/house_status.csv` before interpreting the results. House 1 had no positive test windows for the locked label definition. House 2 and House 3 have held-out metrics. The 7-day paired intervals for the utility-minus-frequency AP comparison include zero in both households. The Household benchmark for December consists of three sessions on the same evening of 13 December 2026 in Vietnam time.
