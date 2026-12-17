package org.uopp.core;

import java.util.*;

/**
 * Independently implemented EXACT sliding-window objective baselines, not author code.
 * These enumerate all valid windows and aggregate by order pattern. Selection objectives:
 *   window-frequency = count; window-recency = exp-weighted count;
 *   window-stability = UOPP's own 1/(1+CV) gap REGULARITY PROXY,
 *   window-utility = same exact UOPP ranking without RUOB (different implementation).
 * DO NOT label these implementations OPP-Miner, OPF-Miner, or SOPP-Miner.
 * All candidate feasibility filters use the UOPP paper's support, raw utility and stability.
 * This deliberately uses bounded memory per distinct pattern, not one Integer per window.
 */
public final class WindowBaselineMiner {
  private WindowBaselineMiner() {}
  private static class Agg {
    long count = 0; double recency = 0, utility = 0;
    int last = -1; long ngaps = 0, gapSum = 0, gapSquares = 0;
    void add(int start, double decay, double u) {
      if (last >= 0) {
        long gap = (long) start - last;
        ngaps++; gapSum += gap; gapSquares += gap*gap;
      }
      count++; recency += decay; utility += decay*u; last = start;
    }
    double stability(MinerConfig cfg) {
      if (count == 2 && cfg.singleGapStable) return 1.0;
      return Scoring.stabilityFromGapMoments(ngaps,gapSum,gapSquares);
    }
  }
  private record Item(Pattern pattern,Agg a,double objective) {}
  public static MinerResult mine(TimeSeries ts, MinerConfig c, String rule) {
    c.validate(ts.length());
    if(!Set.of("window-frequency","window-recency","window-stability","window-utility").contains(rule))
      throw new IllegalArgumentException("Unknown objective: "+rule);
    if(c.mode != MinerConfig.Mode.TOPK) throw new IllegalArgumentException("window baseline needs topk mode");
    long startTime = System.nanoTime();
    MinerResult result = new MinerResult(new ArrayList<>());
    Map<Pattern,Agg> all = new HashMap<>();
    for (int m=c.minLen;m<=c.maxLen;m++) {
      for (int s=0;s+m<=ts.length();s++) {
        if (!ts.isObserved(s, m)) continue;
        Pattern p=RankEncoder.encode(ts.values,s,m);
        if(p==null) { result.tieWindowsSkipped++; continue; }
        Agg a=all.computeIfAbsent(p,k->new Agg());
        a.add(s,ts.decayAtEnd(s+m-1,c),ts.averageUtility(s,m));
      }
    }
    result.nodesVisited=all.size();
    List<Item> eligible=new ArrayList<>();
    for(var entry:all.entrySet()) {
      Agg a=entry.getValue();
      double stability = a.stability(c);
      if(a.count < c.minSupport || a.utility<c.minUtility || stability<c.minStability) continue;
      double objective=switch(rule) {
        case "window-frequency" -> a.count;
        case "window-recency" -> a.recency;
        case "window-stability" -> stability;
        case "window-utility" -> a.utility*(c.alpha+(1.0-c.alpha)*stability);
        default -> throw new IllegalArgumentException("Unknown objective: "+rule);
      };
      eligible.add(new Item(entry.getKey(),a,objective));
    }
    eligible.sort((a,b)-> {
      int cmp=Double.compare(b.objective(),a.objective());
      if(cmp!=0) return cmp;
      cmp=Long.compare(b.a().count,a.a().count);
      if(cmp!=0) return cmp;
      return a.pattern().compareTo(b.pattern());
    });
    if(eligible.size()>c.k) eligible=eligible.subList(0,c.k);
    // Reconstruct occurrence lists ONLY for selected patterns (paper CSV requires starts).
    Map<Pattern,List<Integer>> selected=new HashMap<>();
    for (Item i:eligible) selected.put(i.pattern(),new ArrayList<>());
    Map<Integer,List<Pattern>> byLen=new TreeMap<>();
    for(Item i:eligible) byLen.computeIfAbsent(i.pattern.length(),k->new ArrayList<>()).add(i.pattern());
    for(int m:byLen.keySet()) for(int s=0;s+m<=ts.length();s++) {
      if (!ts.isObserved(s, m)) continue;
      Pattern p=RankEncoder.encode(ts.values,s,m);
      List<Integer> occ=selected.get(p);
      if(occ!=null) occ.add(s);
    }
    for(Item i:eligible) {
      PatternStats ps=Scoring.stats(ts,i.pattern(),selected.get(i.pattern()),c);
      if(ps.support!=i.a.count) throw new AssertionError("Window aggregate support mismatch");
      if(Math.abs(ps.utilityScore-i.a.utility)>1e-7*Math.max(1,Math.abs(ps.utilityScore)))
        throw new AssertionError("Window aggregate utility mismatch for "+i.pattern());
      result.patterns.add(ps);
    }
    // Output sorted according to that baseline's own objective; CSV's score remains UOPP score.
    result.runtimeNanos=System.nanoTime()-startTime;
    Runtime rt=Runtime.getRuntime(); result.approxPeakBytes=rt.totalMemory()-rt.freeMemory();
    return result;
  }
}
