package org.uopp.core;

import java.util.*;

/** Exact enumeration oracle: enumerate every strict window for every length, then aggregate by rank pattern. */
public final class NaiveUOPPMiner {
    private final TimeSeries ts;
    private final MinerConfig cfg;

    public NaiveUOPPMiner(TimeSeries ts, MinerConfig cfg) { this.ts = ts; this.cfg = cfg; cfg.validate(ts.length()); }

    public MinerResult mine() {
        long t0 = System.nanoTime();
        Map<Pattern,List<Integer>> all = new HashMap<>();
        MinerResult res = new MinerResult(new ArrayList<>());
        for (int m = cfg.minLen; m <= cfg.maxLen; m++) {
            for (int s = 0; s + m <= ts.length(); s++) {
                if (!ts.isObserved(s, m)) continue;
                Pattern p = RankEncoder.encode(ts.values, s, m);
                if (p == null) { res.tieWindowsSkipped++; continue; }
                all.computeIfAbsent(p, k -> new ArrayList<>()).add(s);
            }
        }
        List<PatternStats> candidates = new ArrayList<>();
        for (Map.Entry<Pattern,List<Integer>> e : all.entrySet()) {
            res.nodesVisited++;
            PatternStats st = Scoring.stats(ts, e.getKey(), e.getValue(), cfg);
            if (st.support >= cfg.minSupport && st.utilityScore >= cfg.minUtility && st.stability >= cfg.minStability) {
                candidates.add(st);
            }
        }
        if (cfg.mode == MinerConfig.Mode.TOPK) {
            candidates.sort(PatternStats.BEST_FIRST);
            if (candidates.size() > cfg.k) candidates = new ArrayList<>(candidates.subList(0, cfg.k));
        } else {
            candidates.sort(Comparator.comparing(a -> a.pattern));
        }
        res.patterns.addAll(candidates);
        res.runtimeNanos = System.nanoTime() - t0;
        Runtime r = Runtime.getRuntime();
        res.approxPeakBytes = r.totalMemory() - r.freeMemory();
        return res;
    }
}
