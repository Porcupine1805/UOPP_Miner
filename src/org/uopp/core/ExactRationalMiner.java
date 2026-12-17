package org.uopp.core;

import java.util.*;

/** Exact F/Q/feasibility/direct RUOB on alpha=1,lambda=0,minStability=0.
 * Stability is a display-only binary64 statistic. This is not a general exp/sqrt certificate.
 * Growth uses projected starts; window/naive aliases use one exhaustive enumeration path.
 */
public final class ExactRationalMiner {
    private final TimeSeries ts;
    private final MinerConfig cfg;
    private final ExactRational[] prefix;
    private final ExactRational minimum;
    private final PriorityQueue<PatternStats> heap = new PriorityQueue<>();
    private final List<PatternStats> threshold = new ArrayList<>();
    private final MinerResult result = new MinerResult(new ArrayList<>());
    private ExactRationalMiner(TimeSeries ts, MinerConfig cfg) {
        this.ts = ts; this.cfg = cfg; cfg.validate(ts.length());
        if (cfg.arithmetic != MinerConfig.Arithmetic.EXACT_RATIONAL)
            throw new IllegalArgumentException("exact-rational policy required");
        if (ts.hasObservationMask())
            throw new IllegalArgumentException("exact-rational does not accept an observation mask");
        prefix = new ExactRational[ts.length() + 1]; prefix[0] = ExactRational.ZERO;
        for (int i=0; i<ts.length(); i++) prefix[i+1] = prefix[i].add(ExactRational.fromDouble(ts.utilities[i]));
        minimum = ExactRational.fromDouble(cfg.minUtility);
    }
    private ExactRational average(int start, int length) {
        return prefix[start+length].subtract(prefix[start]).divide(length);
    }
    private ExactRational bound(List<Integer> starts, int m) {
        ExactRational total = ExactRational.ZERO;
        for (int s : starts) {
            ExactRational best = ExactRational.ZERO;
            for (int len=m; len<=Math.min(cfg.maxLen, ts.length()-s); len++) {
                ExactRational own = average(s,len);
                if (own.compareTo(best)>0) best=own;
            }
            total=total.add(best);
        }
        return total;
    }
    private PatternStats stats(Pattern p, List<Integer> starts, boolean needBound) {
        ExactRational total = ExactRational.ZERO;
        for (int s : starts) total=total.add(prefix[s+p.length()].subtract(prefix[s]));
        ExactRational score=total.divide(p.length());
        ExactRational upper=needBound ? bound(starts,p.length()) : null;
        return new PatternStats(p, starts, score.displayDouble(), Scoring.stability(starts),
                score.displayDouble(), upper==null?Double.NaN:upper.displayDouble(), score, upper);
    }
    private void accept(PatternStats st) {
        if (st.pattern.length()<cfg.minLen || st.support<cfg.minSupport || st.exactScore.compareTo(minimum)<0) return;
        if (cfg.mode==MinerConfig.Mode.THRESHOLD) threshold.add(st);
        else if(heap.size()<cfg.k) heap.add(st);
        else if(st.compareTo(heap.peek())>0) {heap.poll();heap.add(st);}
    }
    private void dfs(Pattern p, List<Integer> starts) {
        result.nodesVisited++;
        if (starts.size()<cfg.minSupport) {result.supportPrunes++;return;}
        PatternStats st=stats(p,starts,cfg.useUtilityBound); accept(st);
        if(p.length()>=cfg.maxLen)return;
        ExactRational cutoff=minimum;
        if(cfg.mode==MinerConfig.Mode.TOPK && heap.size()>=cfg.k && heap.peek().exactScore.compareTo(cutoff)>0)
            cutoff=heap.peek().exactScore;
        // Equality must stay eligible for support/lexicographic tie-breaking.
        if(cfg.useUtilityBound && st.exactRuob.compareTo(cutoff)<0) {result.utilityPrunes++;return;}
        Map<Pattern,List<Integer>> children=new TreeMap<>();
        for(int s:starts) {
            if(s+p.length()>=ts.length())continue;
            int rank=RankEncoder.extensionRank(ts.values,s,p.length());
            if(rank==0) {result.tieWindowsSkipped++;continue;}
            Pattern child=RankEncoder.insertRank(p,rank);
            children.computeIfAbsent(child,k->new ArrayList<>()).add(s);
        }
        result.generatedChildren+=children.size();
        for(var entry:children.entrySet())dfs(entry.getKey(),entry.getValue());
    }
    private MinerResult finish(long before) {
        List<PatternStats> selected=cfg.mode==MinerConfig.Mode.TOPK?new ArrayList<>(heap):threshold;
        selected.sort(cfg.mode==MinerConfig.Mode.TOPK?PatternStats.BEST_FIRST:Comparator.comparing(s->s.pattern));
        for(PatternStats st:selected) result.patterns.add(st.exactRuob==null?stats(st.pattern,st.starts,true):st);
        result.runtimeNanos=System.nanoTime()-before;
        Runtime rt=Runtime.getRuntime();result.approxPeakBytes=rt.totalMemory()-rt.freeMemory();return result;
    }
    public static MinerResult mine(TimeSeries ts, MinerConfig cfg, String method) {
        if(!Set.of("growth","nobound","naive","window-utility").contains(method))
            throw new IllegalArgumentException("exact-rational supports growth|nobound|naive|window-utility only");
        long t=System.nanoTime();ExactRationalMiner miner=new ExactRationalMiner(ts,cfg);
        if(method.equals("growth")||method.equals("nobound")) {
            List<Integer> up=new ArrayList<>(),down=new ArrayList<>();
            for(int s=0;s+1<ts.length();s++) {
                if(ts.values[s]==ts.values[s+1]) {miner.result.tieWindowsSkipped++;continue;}
                (ts.values[s]<ts.values[s+1]?up:down).add(s);
            }
            if(!up.isEmpty())miner.dfs(new Pattern(new int[]{1,2}),up);
            if(!down.isEmpty())miner.dfs(new Pattern(new int[]{2,1}),down);
        } else {
            Map<Pattern,List<Integer>> all=new HashMap<>();
            for(int m=cfg.minLen;m<=cfg.maxLen;m++)for(int s=0;s+m<=ts.length();s++) {
                Pattern p=RankEncoder.encode(ts.values,s,m);
                if(p==null){miner.result.tieWindowsSkipped++;continue;}
                all.computeIfAbsent(p,k->new ArrayList<>()).add(s);
            }
            for(var entry:all.entrySet()){miner.result.nodesVisited++;miner.accept(miner.stats(entry.getKey(),entry.getValue(),false));}
        }
        return miner.finish(t);
    }
    /** Score an externally generated complete inventory, with the same exact decision policy. */
    public static MinerResult selectInventory(TimeSeries ts, MinerConfig cfg, Map<Pattern,List<Integer>> inventory) {
        long t=System.nanoTime();ExactRationalMiner miner=new ExactRationalMiner(ts,cfg);
        for(var entry:inventory.entrySet()) {
            if(entry.getKey().length()<cfg.minLen||entry.getKey().length()>cfg.maxLen)continue;
            miner.result.nodesVisited++;miner.accept(miner.stats(entry.getKey(),entry.getValue(),false));
        }
        return miner.finish(t);
    }
}
