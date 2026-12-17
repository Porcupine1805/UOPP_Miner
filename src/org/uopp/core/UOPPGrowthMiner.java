package org.uopp.core;

import java.util.*;
import java.util.function.Consumer;

/** Exact projected-occurrence UOPP miner with support and RUOB pruning. */
public final class UOPPGrowthMiner {
    private final TimeSeries ts;
    private final MinerConfig cfg;
    private final PriorityQueue<PatternStats> heap;
    private final List<PatternStats> thresholdOut;
    private final MinerResult counters;
    private final Consumer<PruningDecision> pruningTrace;
    private RUOBCache boundCache;
    private boolean mined;

    public UOPPGrowthMiner(TimeSeries ts, MinerConfig cfg) {
        this(ts, cfg, null);
    }

    public record PruningDecision(Pattern pattern, double bound, double cutoff, boolean pruned) {}

    public UOPPGrowthMiner(TimeSeries ts, MinerConfig cfg, Consumer<PruningDecision> pruningTrace) {
        this.ts = ts;
        this.cfg = cfg;
        cfg.validate(ts.length());
        this.heap = cfg.mode == MinerConfig.Mode.TOPK ? new PriorityQueue<>() : null;
        this.thresholdOut = cfg.mode == MinerConfig.Mode.THRESHOLD ? new ArrayList<>() : null;
        this.counters = new MinerResult(new ArrayList<>());
        this.pruningTrace = pruningTrace;
    }

    public MinerResult mine() {
        if (mined) throw new IllegalStateException("create a fresh miner for each run");
        mined = true;
        long mem0 = usedMemory();
        long t0 = System.nanoTime();
        boundCache = RUOBCache.create(ts, cfg);
        counters.boundCacheUsed = boundCache != null;
        IntStarts rising = new IntStarts(), falling = new IntStarts();
        for (int s = 0; s + 1 < ts.length(); s++) {
            if (!ts.isObserved(s, 2)) continue;
            if (ts.values[s] == ts.values[s + 1]) { counters.tieWindowsSkipped++; continue; }
            (ts.values[s] < ts.values[s + 1] ? rising : falling).addInt(s);
        }
        if (!rising.isEmpty()) dfs(new Pattern(new int[]{1,2}), rising.freeze());
        if (!falling.isEmpty()) dfs(new Pattern(new int[]{2,1}), falling.freeze());
        List<PatternStats> out;
        if (cfg.mode == MinerConfig.Mode.TOPK) {
            out = new ArrayList<>(heap);
            out.sort(PatternStats.BEST_FIRST);
        } else {
            out = thresholdOut;
            out.sort(Comparator.comparing((PatternStats a) -> a.pattern));
        }
        if (!cfg.useUtilityBound) {
            List<PatternStats> withBounds = new ArrayList<>(out.size());
            for (PatternStats st : out) withBounds.add(Scoring.stats(ts, st.pattern, st.starts, cfg));
            out = withBounds;
        }
        counters.runtimeNanos = System.nanoTime() - t0;
        counters.approxPeakBytes = Math.max(mem0, usedMemory());
        counters.patterns.clear();
        counters.patterns.addAll(out);
        return counters;
    }

    private void dfs(Pattern p, List<Integer> starts) {
        counters.nodesVisited++;
        if (starts.size() < cfg.minSupport) { counters.supportPrunes++; return; }
        PatternStats st = Scoring.stats(ts, p, starts, cfg, boundCache, cfg.useUtilityBound);
        boolean supportOK = st.support >= cfg.minSupport;
        boolean stabilityOK = st.stability >= cfg.minStability;
        boolean utilityOK = st.utilityScore >= cfg.minUtility;

        if (p.length() >= cfg.minLen && supportOK && stabilityOK && utilityOK) accept(st);

        if (p.length() >= cfg.maxLen) return;
        if (!supportOK) { counters.supportPrunes++; return; }

        double threshold = cfg.minUtility;
        if (cfg.mode == MinerConfig.Mode.TOPK && heap.size() >= cfg.k) threshold = Math.max(threshold, heap.peek().score);
        // Composite score <= raw utilityScore <= RUOB because stability factor <= 1.
        if (cfg.useUtilityBound) {
            boolean prune = st.ruob + 1e-12 < threshold;
            if (pruningTrace != null) pruningTrace.accept(new PruningDecision(p, st.ruob, threshold, prune));
            if (prune) {
                counters.utilityPrunes++;
                return;
            }
        }

        int m = p.length();
        IntStarts[] buckets = new IntStarts[m + 2];
        for (int s : starts) {
            if (s + m >= ts.length()) continue;
            if (!ts.isObserved(s + m, 1)) continue;
            int rank = RankEncoder.extensionRank(ts.values, s, m);
            if (rank == 0) { counters.tieWindowsSkipped++; continue; }
            if (buckets[rank] == null) buckets[rank] = new IntStarts();
            buckets[rank].addInt(s);
        }
        Map<Pattern,List<Integer>> children = new TreeMap<>();
        for (int rank = 1; rank <= m + 1; rank++) {
            if (buckets[rank] != null) children.put(RankEncoder.insertRank(p, rank), buckets[rank].freeze());
        }
        counters.generatedChildren += children.size();
        for (Map.Entry<Pattern,List<Integer>> e : children.entrySet()) dfs(e.getKey(), e.getValue());
    }

    private void accept(PatternStats st) {
        if (cfg.mode == MinerConfig.Mode.THRESHOLD) {
            thresholdOut.add(st);
        } else if (heap.size() < cfg.k) {
            heap.add(st);
        } else if (st.compareTo(heap.peek()) > 0) {
            heap.poll();
            heap.add(st);
        }
    }

    private static long usedMemory() {
        Runtime r = Runtime.getRuntime();
        return r.totalMemory() - r.freeMemory();
    }
}
