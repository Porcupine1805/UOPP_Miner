package org.uopp.core;
import java.util.*;
/** Defined selection-rule baselines on one common exact occurrence inventory.
 * IMPORTANT: These are NOT copies of published OPP-Miner, OPF-Miner or SOPP-Miner algorithms.
 * For fairness these baselines use identical UOPP feasibility and rank matching;
 * output scores retain native UOPP scores for evaluation (not sorting).
 */
public final class SelectionBaselines {
  private SelectionBaselines() {}
  public static MinerResult mine(TimeSeries ts, MinerConfig c, String rule) {
    c.validate(ts.length());
    long t0=System.nanoTime();
    if(c.mode != MinerConfig.Mode.TOPK) throw new IllegalArgumentException("selection baselines require topk");
    MinerConfig ref=new MinerConfig();
    ref.mode=MinerConfig.Mode.THRESHOLD;
    ref.minLen=c.minLen; ref.maxLen=c.maxLen; ref.minSupport=c.minSupport;
    ref.minUtility=c.minUtility; ref.minStability=c.minStability;
    ref.lambda=c.lambda; ref.alpha=c.alpha;
    ref.halfLifeSeconds=c.halfLifeSeconds; ref.singleGapStable=c.singleGapStable;
    MinerResult all=new NaiveUOPPMiner(ts, ref).mine();
    Comparator<PatternStats> cmp;
    switch(rule) {
      case "frequency": cmp=Comparator.comparingInt((PatternStats s)->s.support).reversed(); break;
      case "recency": cmp=Comparator.comparingDouble((PatternStats s)->
        s.starts.stream().mapToDouble(t->ts.decayAtEnd(t+s.pattern.length()-1,c)).sum()).reversed(); break;
      case "stability": cmp=Comparator.comparingDouble((PatternStats s)->s.stability).reversed(); break;
      default: throw new IllegalArgumentException("baseline rule must be frequency|recency|stability");
    }
    // Deterministic ties: support descending, rank code ascending, independent of UOPP utility.
    cmp=cmp.thenComparing(Comparator.comparingInt((PatternStats s)->s.support).reversed()).thenComparing(s->s.pattern);
    all.patterns.sort(cmp);
    if(all.patterns.size()>c.k) all.patterns.subList(c.k, all.patterns.size()).clear();
    all.runtimeNanos=System.nanoTime()-t0;
    return all;
  }
}
