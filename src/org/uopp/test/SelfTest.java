package org.uopp.test;

import org.uopp.core.*;
import java.util.*;

public final class SelfTest {
    public static void main(String[] args) {
        testRanks();
        testToy();
        testReduction();
        randomizedDifferential();
        System.out.println("ALL SELF-TESTS PASSED");
    }

    private static void testRanks() {
        double[] x = {1,3,2,4};
        eq("1-3-2", RankEncoder.encode(x,0,3).toString(), "rank 132");
        eq("2-1-3", RankEncoder.encode(x,1,3).toString(), "rank 213");
        double[] tie = {1,2,2};
        if (RankEncoder.encode(tie,0,3) != null) fail("ties must be invalid");
    }

    private static void testToy() {
        double[] x = {3,37,23,49,24,12,22,18,32,31,27,1};
        double[] u = {1,1,1,1,1,1,1,1,1,1,50,50};
        TimeSeries ts = new TimeSeries("toy", x, u);
        MinerConfig c = new MinerConfig();
        c.mode = MinerConfig.Mode.THRESHOLD; c.minLen=3; c.maxLen=3; c.minSupport=1; c.minUtility=0; c.lambda=0;
        MinerResult r = new UOPPGrowthMiner(ts,c).mine();
        Map<String,PatternStats> m = map(r.patterns);
        if (!m.containsKey("1-3-2") || !m.containsKey("2-1-3")) fail("toy patterns missing");
        PatternStats p132 = m.get("1-3-2");
        eq(4, p132.support, "toy support 132");
        near(4.0, p132.utilityScore, 1e-10, "toy utility 132");
        PatternStats p321 = m.get("3-2-1");
        // 321 is less frequent than 132 but concentrates the high-utility tail occurrences.
        eq(3, p321.support, "toy support 321");
        near(52.0, p321.utilityScore, 1e-10, "toy utility 321");
    }

    private static void testReduction() {
        double[] x = {1,3,2,4,6,5,7,9,8};
        TimeSeries ts = new TimeSeries("red", x, UtilityModels.constant(x));
        MinerConfig c = new MinerConfig(); c.mode=MinerConfig.Mode.THRESHOLD; c.maxLen=5; c.minSupport=1; c.lambda=0; c.alpha=1;
        MinerResult r = new UOPPGrowthMiner(ts,c).mine();
        for (PatternStats s : r.patterns) near(s.support, s.utilityScore, 1e-12, "constant-utility reduction");
    }

    private static void randomizedDifferential() {
        Random rnd = new Random(7);
        for (int t = 0; t < 100; t++) {
            int n = 8 + rnd.nextInt(8);
            double[] x = new double[n];
            double[] u = new double[n];
            // strictly unique values with a tiny index perturbation
            for (int i=0;i<n;i++) { x[i]=rnd.nextDouble()*1000 + i*1e-6; u[i]=0.01+rnd.nextDouble()*10; }
            TimeSeries ts = new TimeSeries("r"+t,x,u);
            MinerConfig c = new MinerConfig();
            c.mode=MinerConfig.Mode.THRESHOLD; c.minLen=2; c.maxLen=Math.min(6,n); c.minSupport=1+rnd.nextInt(3); c.minUtility=rnd.nextDouble()*10; c.lambda=rnd.nextDouble()*0.1; c.alpha=1;
            Set<String> a = keys(new NaiveUOPPMiner(ts,c).mine().patterns);
            Set<String> b = keys(new UOPPGrowthMiner(ts,c).mine().patterns);
            if (!a.equals(b)) fail("differential threshold mismatch test="+t+" naive="+a.size()+" growth="+b.size());

            MinerConfig k = new MinerConfig();
            k.mode=MinerConfig.Mode.TOPK; k.minLen=2; k.maxLen=Math.min(6,n); k.minSupport=1; k.k=5; k.lambda=rnd.nextDouble()*0.1; k.alpha=1;
            List<PatternStats> na = new NaiveUOPPMiner(ts,k).mine().patterns;
            List<PatternStats> gr = new UOPPGrowthMiner(ts,k).mine().patterns;
            if (na.size()!=gr.size()) fail("topk size mismatch");
            for (int i=0;i<na.size();i++) {
                if (!na.get(i).pattern.equals(gr.get(i).pattern) || Math.abs(na.get(i).score-gr.get(i).score)>1e-9) {
                    fail("topk mismatch test="+t+" at="+i+" naive="+na.get(i).pattern+" growth="+gr.get(i).pattern);
                }
            }
        }
    }

    private static Map<String,PatternStats> map(List<PatternStats> x) { Map<String,PatternStats> m=new HashMap<>(); for(PatternStats s:x)m.put(s.pattern.toString(),s);return m; }
    private static Set<String> keys(List<PatternStats> x) { Set<String>s=new TreeSet<>();for(PatternStats p:x)s.add(p.pattern.toString());return s; }
    private static void eq(String a,String b,String msg){if(!Objects.equals(a,b))fail(msg+" expected="+a+" got="+b);}    
    private static void eq(int a,int b,String msg){if(a!=b)fail(msg+" expected="+a+" got="+b);}    
    private static void near(double a,double b,double e,String msg){if(Math.abs(a-b)>e)fail(msg+" expected="+a+" got="+b);}    
    private static void fail(String msg){throw new AssertionError(msg);}    
}
