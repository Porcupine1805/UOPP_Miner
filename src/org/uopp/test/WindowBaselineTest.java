package org.uopp.test;

import org.uopp.core.*;
import java.nio.file.*;
import java.util.*;
public final class WindowBaselineTest {
  private static void test(TimeSeries ts) {
    MinerConfig c=new MinerConfig();c.minLen=3;c.maxLen=Math.min(ts.length(),5);c.mode=MinerConfig.Mode.TOPK;c.k=5;
    c.lambda=0.1; c.alpha=0.75;
    agree(new NaiveUOPPMiner(ts,c).mine(), IndexedUOPPMiner.mine(ts,c));
    for(String mode:List.of("window-frequency","window-recency","window-stability","window-utility")) {
      MinerResult r=WindowBaselineMiner.mine(ts,c,mode);
      if(r.patterns.size()>c.k) throw new AssertionError("too many patterns");
      for(PatternStats p:r.patterns) {
        if(p.support < c.minSupport || p.utilityScore+1e-12<c.minUtility || p.stability+1e-12<c.minStability) throw new AssertionError("infeasible");
      }
      if(mode.equals("window-utility")) {
        MinerResult oracle=new NaiveUOPPMiner(ts,c).mine();
        Set<Pattern> expected=new HashSet<>(),actual=new HashSet<>();
        for(PatternStats s:oracle.patterns) expected.add(s.pattern);
        for(PatternStats s:r.patterns) actual.add(s.pattern);
        if(!expected.equals(actual)) throw new AssertionError("window utility differs from oracle: "+expected+" "+actual);
      }
    }
  }
  private static void agree(MinerResult a, MinerResult b) {
    if (a.patterns.size() != b.patterns.size()) throw new AssertionError("pattern count");
    for (int i = 0; i < a.patterns.size(); i++) {
      PatternStats x = a.patterns.get(i), y = b.patterns.get(i);
      if (!x.pattern.equals(y.pattern) || !x.starts.equals(y.starts)
          || Math.abs(x.score - y.score) > 1e-12 || Math.abs(x.ruob - y.ruob) > 1e-12)
        throw new AssertionError("different ranks or statistics at " + i + ": " + x.pattern + " " + y.pattern);
    }
  }

  private static void timedMask() throws Exception {
    Path csv = Files.createTempFile("uopp-timestamp", ".csv");
    try {
      Files.writeString(csv, """
              value,utility,time_seconds,observed
              0,1,0,1
              2,1,10,1
              1,1,20,0
              3,1,40,1
              4,1,100,1
              """);
      TimeSeries ts = CsvIO.readSeries(csv, "external", 42, 1, 0, true, true);
      MinerConfig c = new MinerConfig();
      c.maxLen = 4;
      c.alpha = 0;
      c.halfLifeSeconds = 90;
      c.singleGapStable = true;
      MinerResult baseline = new NaiveUOPPMiner(ts,c).mine();
      PatternStats p = baseline.patterns.getFirst();
      if (baseline.patterns.size() != 1 || !p.starts.equals(List.of(0, 3))
          || p.stability != 1 || Math.abs(p.score - 1.5) > 1e-12)
        throw new AssertionError("incorrect physical half-life, mask, or single-gap score");
      agree(baseline, IndexedUOPPMiner.mine(ts,c));
      agree(baseline, new UOPPGrowthMiner(ts,c).mine());
      agree(baseline, WindowBaselineMiner.mine(ts,c,"window-utility"));
      c.cacheUtilityBound = false;
      agree(baseline, new UOPPGrowthMiner(ts,c).mine());
      c.singleGapStable = false;
      if (new UOPPGrowthMiner(ts,c).mine().patterns.getFirst().score != 0.0)
        throw new AssertionError("original two-occurrence convention was not preserved");
    } finally {
      Files.deleteIfExists(csv);
    }
  }

  public static void main(String[] args) throws Exception {
    double[] x={3,37,23,49,24,12,22,18,32,31,27,1},u={1,1,1,1,1,1,1,1,1,1,50,50};
    test(new TimeSeries("D12",x,u));
    double[] ones=new double[x.length]; Arrays.fill(ones,1.0);
    TimeSeries constant = new TimeSeries("D12-constant",x,ones);
    MinerConfig zero=new MinerConfig(); zero.mode=MinerConfig.Mode.TOPK;zero.minLen=3;zero.maxLen=5;zero.k=5;
    Set<Pattern> expected=new HashSet<>(),seen=new HashSet<>();
    for(PatternStats z:new NaiveUOPPMiner(constant,zero).mine().patterns) expected.add(z.pattern);
    for(PatternStats z:WindowBaselineMiner.mine(constant,zero,"window-frequency").patterns) seen.add(z.pattern);
    if(!expected.equals(seen)) throw new AssertionError("frequency support reduction mismatch");
    zero.lambda=0.2; expected.clear();seen.clear();
    for(PatternStats z:new NaiveUOPPMiner(constant,zero).mine().patterns) expected.add(z.pattern);
    for(PatternStats z:WindowBaselineMiner.mine(constant,zero,"window-recency").patterns) seen.add(z.pattern);
    if(!expected.equals(seen)) throw new AssertionError("recency reduction mismatch");
    Random rand=new Random(20261012);
    for(int t=0;t<80;t++) {
      int n=12+rand.nextInt(8); double[] a=new double[n],b=new double[n];
      for(int j=0;j<n;j++){a[j]=rand.nextInt(18);b[j]=rand.nextInt(4);}
      test(new TimeSeries("random",a,b));
    }
    timedMask();
    System.out.println("PASS WindowBaselineTest: D12 + 80 random datasets, indexed parity and timed/masked scoring");
  }
}
