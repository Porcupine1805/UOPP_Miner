package org.uopp.core;

import java.util.List;

/** Suffix maxima over length: R_m(s)=max(w(s,m),R_{m+1}(s)). */
final class RUOBCache {
    private final double[][] envelope;
    private RUOBCache(double[][] envelope) { this.envelope = envelope; }
    static RUOBCache create(TimeSeries ts, MinerConfig cfg) {
        long bytes = 8L * (cfg.maxLen - 1) * ts.length();
        // Bound cache is optional; never reserve more than 1/8 of the heap or 256 MiB.
        long budget = Math.min(256L << 20, Runtime.getRuntime().maxMemory() / 8);
        if (!cfg.useUtilityBound || !cfg.cacheUtilityBound || bytes > budget) return null;
        double[][] cache = new double[cfg.maxLen + 2][];
        for (int m = cfg.maxLen; m >= 2; m--) {
            double[] row = new double[ts.length()];
            for (int s = 0; s + m <= ts.length(); s++) {
                double own = Scoring.contribution(ts, s, m, cfg);
                row[s] = m == cfg.maxLen ? own : Math.max(own, cache[m + 1][s]);
            }
            cache[m] = row;
        }
        return new RUOBCache(cache);
    }
    double bound(List<Integer> starts, int length) {
        double total = 0;
        double[] row = envelope[length];
        for (int s : starts) total += row[s];
        return total;
    }
}
