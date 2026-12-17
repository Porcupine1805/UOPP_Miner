package org.uopp.test;

import org.uopp.core.*;
import java.nio.file.*;
import java.util.*;

/** Tests input failures and the actual bound against all observed descendant windows. */
public final class BoundaryTest {
    private static void require(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }
    private static void invalid(Runnable action) {
        try { action.run(); } catch (IllegalArgumentException expected) { return; }
        throw new AssertionError("invalid input accepted");
    }
    public static void main(String[] args) throws Exception {
        require(RankEncoder.encode(new double[]{-0.0,0.0},0,2)==null,"signed zero is a tie");
        Pattern p=RankEncoder.encode(new double[]{-0.0,1.0,0.0},0,2);
        require(RankEncoder.extend(p,new double[]{-0.0,1.0,0.0},0)==null,"extension signed-zero tie");
        for (double bad : new double[]{Double.NaN,Double.POSITIVE_INFINITY}) {
            MinerConfig cfg=new MinerConfig();cfg.maxLen=2;cfg.lambda=bad;
            invalid(()->cfg.validate(2));
            cfg.lambda=0;cfg.minUtility=bad;invalid(()->cfg.validate(2));
        }
        invalid(()->new TimeSeries("overflow",new double[]{1,2},new double[]{Double.MAX_VALUE,Double.MAX_VALUE}));
        double[] normalized=UtilityModels.normalizeMeanOne(new double[]{Double.MAX_VALUE,Double.MAX_VALUE});
        require(normalized[0]==1 && normalized[1]==1,"mean normalization overflow");
        invalid(()->UtilityModels.synthetic(new double[]{1,2},42,Double.NaN,0));
        invalid(()->UtilityModels.synthetic(new double[]{1,2},42,1,Double.NaN));
        Path temp=Files.createTempFile("uopp_csv_", ".csv");
        try {
            Files.writeString(temp,"\uFEFFvalue,utility\n1,1\n2,2\n3,\n");
            try { CsvIO.readSeries(temp,"external",42,1,0);throw new AssertionError("missing utility accepted"); }
            catch (java.io.IOException expected) { }
            Files.writeString(temp,"time,utility\n1,1\n2,2\n");
            try { CsvIO.readSeries(temp,"external",42,1,0);throw new AssertionError("value header absent"); }
            catch (java.io.IOException expected) { }
            Files.writeString(temp,"# comment\n\nvalue,utility\n1,1\n2,2\n");
            require(CsvIO.readSeries(temp,"external",42,1,0).length()==2,"CSV comments");
        } finally { Files.deleteIfExists(temp); }
        TimeSeries dynamic=new TimeSeries("dynamic",new double[]{1,3,2},new double[]{1e16,.125,.125});
        require(dynamic.utilitySum(1,2)==.25,"small window lost after huge utility prefix");
        double[] copy=dynamic.utilitiesCopy();copy[1]=100;
        require(dynamic.utilitySum(1,2)==.25,"mutable public utility copy");
        MinerConfig tiny=new MinerConfig();tiny.maxLen=3;tiny.minUtility=1e-13;
        TimeSeries zero=new TimeSeries("zero",new double[]{1,3,2},new double[]{0,0,0});
        require(new UOPPGrowthMiner(zero,tiny).mine().patterns.isEmpty(),"positive threshold accepted zero utility");
        require(WindowBaselineMiner.mine(zero,tiny,"window-utility").patterns.isEmpty(),"baseline ignored tiny threshold");
        invalid(()->new Pattern(new int[]{1,1}));
        invalid(()->RankEncoder.encode(new double[]{1,Double.NaN},0,2));
        Random random=new Random(20261014);
        int checked=0;
        for (int trial=0;trial<100;trial++) {
            double[] x=new double[12],u=new double[12];
            for(int i=0;i<x.length;i++){x[i]=random.nextInt(8);u[i]=random.nextInt(10);}
            TimeSeries ts=new TimeSeries("bound",x,u);
            MinerConfig cfg=new MinerConfig();cfg.mode=MinerConfig.Mode.THRESHOLD;cfg.maxLen=6;cfg.lambda=0.03;
            List<PatternStats> all=new NaiveUOPPMiner(ts,cfg).mine().patterns;
            for(PatternStats parent:all) for(PatternStats child:all) {
                if(child.pattern.length()<parent.pattern.length())continue;
                double[] prefix=new double[parent.pattern.length()];
                for(int i=0;i<prefix.length;i++)prefix[i]=child.pattern.get(i);
                if(!parent.pattern.equals(RankEncoder.encode(prefix,0,prefix.length)))continue;
                require(parent.starts.containsAll(child.starts),"occurrence inheritance");
                require(child.utilityScore<=parent.ruob+1e-10,"RUOB unsafe");checked++;
            }
        }
        System.out.println("PASS BoundaryTest: signed-zero, nonfinite config, overflow, CSV, "+checked+" descendant bounds");
    }
}
