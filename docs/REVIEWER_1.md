# Reviewer 1 reproducibility notes

## 1. Illustration for the introduction

On D12, rank pattern `132` occurs at starts 1, 3, 6 and 8. Pattern `321` occurs at starts 4, 9 and 10. Frequency favors `132` by four occurrences to three. With recency decay set to zero, the sums of the window utility means are 4 and 52, so weighting occurrences by utility favors `321`. At alpha 0.5, the corresponding composite scores are approximately 3.664 and 41.6. The example illustrates how the declared utility changes the mining ranking.

## 2. Download and reproduce

The [artifact README](../README.md) links the proposed Java implementation, a build and regression suite, and commands for the same data-preparation and experimental entry points. The [data source index](DATA_SOURCES.md) gives provider download links and the accompanying manifest records the exact raw input hashes. The included D12 example runs without a network connection.

## 3. Alpha

The three inputs are Beijing, Jena and Household. The full model run measures alpha 0, 0.5 and 1 with the same task settings. Runtime refers to mining time in ms. Peak RSS is a process-memory measurement in MiB. The top-K report includes Jaccard overlap and mean rank shift among shared patterns. The reference for the alpha rows is alpha 0.5. See the [time and memory table](../evidence/november/model/summary_median_q25_q75.csv), [rank comparisons](../evidence/november/model/topk_changes.csv) and [figure](../evidence/figures/alpha_sensitivity.pdf).

## 4. Worked envelope contribution

For `132` at start 8 and lambda 0, the allowed lengths 3, 4 and 5 cover the utilities `1, 1, 1, 50, 50`. The three window means are `3/3 = 1`, `53/4 = 13.25`, and `103/5 = 20.6`. The extension envelope uses their maximum, 20.6. For starts 1, 3 and 6, all three permitted windows have mean 1. The parent RUOB is therefore `1 + 1 + 1 + 20.6 = 23.6`. See the [input](../data/toy_uopp.csv), [working trace](../evidence/d12_trace.csv), and [recorded Java output](../evidence/november/d12/topk.csv).
