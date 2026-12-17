package org.uopp.core;

import java.util.*;

/** Length-wise occurrence join indexed by start position, with the common UOPP scorer. */
public final class IndexedUOPPMiner {
    private IndexedUOPPMiner() {}

    public static MinerResult mine(TimeSeries ts, MinerConfig cfg) {
        cfg.validate(ts.length());
        long startTime = System.nanoTime();
        MinerResult result = new MinerResult(new ArrayList<>());
        PriorityQueue<PatternStats> best = new PriorityQueue<>();
        Pattern up = new Pattern(new int[]{1, 2});
        Pattern down = new Pattern(new int[]{2, 1});
        Pattern[] byStart = new Pattern[ts.length() - 1];
        for (int s = 0; s < byStart.length; s++) {
            if (!ts.isObserved(s, 2)) continue;
            if (ts.values[s] < ts.values[s + 1]) byStart[s] = up;
            else if (ts.values[s] > ts.values[s + 1]) byStart[s] = down;
            else result.tieWindowsSkipped++;
        }
        for (int m = 2; m <= cfg.maxLen; m++) {
            if (m >= cfg.minLen) {
                Map<Pattern, IntStarts> groups = new HashMap<>();
                for (int s = 0; s < byStart.length; s++) {
                    Pattern pattern = byStart[s];
                    if (pattern != null) groups.computeIfAbsent(pattern, key -> new IntStarts()).addInt(s);
                }
                result.nodesVisited += groups.size();
                for (var entry : groups.entrySet()) {
                    IntStarts starts = entry.getValue();
                    if (starts.size() < cfg.minSupport) continue;
                    PatternStats stats = Scoring.stats(ts, entry.getKey(), starts.freeze(), cfg, null, false);
                    if (stats.utilityScore < cfg.minUtility || stats.stability < cfg.minStability) continue;
                    if (cfg.mode == MinerConfig.Mode.THRESHOLD) result.patterns.add(stats);
                    else if (best.size() < cfg.k) best.add(stats);
                    else if (stats.compareTo(best.peek()) > 0) {
                        best.poll();
                        best.add(stats);
                    }
                }
            }
            if (m == cfg.maxLen) break;
            Pattern[] joined = new Pattern[byStart.length - 1];
            Map<Pattern, Pattern[]> children = new IdentityHashMap<>();
            for (int s = 0; s < joined.length; s++) {
                Pattern prefix = byStart[s];
                Pattern suffix = byStart[s + 1];
                if (prefix == null || suffix == null) continue;
                double first = ts.values[s], last = ts.values[s + m];
                if (first == last) {
                    result.tieWindowsSkipped++;
                    continue;
                }
                // The suffix orders the last point among all but the first point.
                int rank = suffix.get(m - 1) + (first < last ? 1 : 0);
                Pattern[] bucket = children.computeIfAbsent(prefix, key -> new Pattern[key.length() + 2]);
                if (bucket[rank] == null) {
                    bucket[rank] = RankEncoder.insertRank(prefix, rank);
                    result.generatedChildren++;
                }
                joined[s] = bucket[rank];
            }
            byStart = joined;
        }
        result.patterns.addAll(best);
        result.patterns.sort(cfg.mode == MinerConfig.Mode.TOPK
                ? PatternStats.BEST_FIRST : Comparator.comparing(stats -> stats.pattern));
        result.patterns.replaceAll(stats -> Scoring.stats(ts, stats.pattern, stats.starts, cfg));
        result.runtimeNanos = System.nanoTime() - startTime;
        Runtime runtime = Runtime.getRuntime();
        result.approxPeakBytes = runtime.totalMemory() - runtime.freeMemory();
        return result;
    }
}
