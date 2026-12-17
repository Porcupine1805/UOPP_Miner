package org.uopp.test;
import org.uopp.core.*;
import java.util.*;
public final class RegressionTest {
 static void assertSame(TimeSeries ts, MinerConfig c, String tag) {
  List<PatternStats> a=new NaiveUOPPMiner(ts,c).mine().patterns;
  List<PatternStats> b=new UOPPGrowthMiner(ts,c).mine().patterns;
  MinerConfig no=new MinerConfig(); no.mode=c.mode; no.k=c.k; no.minLen=c.minLen; no.maxLen=c.maxLen;
  no.minSupport=c.minSupport; no.minUtility=c.minUtility; no.minStability=c.minStability;
  no.alpha=c.alpha; no.lambda=c.lambda; no.useUtilityBound=false;
  List<PatternStats> d=new UOPPGrowthMiner(ts,no).mine().patterns;
  compare(a,b,tag+" growth"); compare(a,d,tag+" nobound");
  c.cacheUtilityBound=false;
  compare(a,new UOPPGrowthMiner(ts,c).mine().patterns,tag+" uncached");
  c.cacheUtilityBound=true;
 }
 static void compare(List<PatternStats> a,List<PatternStats> b,String tag) {
  if(a.size()!=b.size()) throw new AssertionError(tag+" size "+a.size()+" "+b.size());
  for(int i=0;i<a.size();i++) {
   PatternStats x=a.get(i),y=b.get(i);
   if(!x.pattern.equals(y.pattern)||Math.abs(x.score-y.score)>1e-8||x.support!=y.support
      ||!x.starts.equals(y.starts)||Math.abs(x.ruob-y.ruob)>1e-8)
    throw new AssertionError(tag+" mismatch rank="+i+" "+x.pattern+" vs "+y.pattern);
  }
 }
 public static void main(String[] z) {
  double[] x={3,37,23,49,24,12,22,18,32,31,27,1};
  for(int v=0;v<4;v++) {
   double[] u=new double[x.length];Arrays.fill(u,v==0?0:v==1?1:0.2);
   if(v==3){u[10]=50;u[11]=50;}
   TimeSeries t=new TimeSeries("D12",x,u);
   for(double alpha:new double[]{0,0.5,1})for(double lambda:new double[]{0,0.05}) {
     MinerConfig c=new MinerConfig();c.mode=MinerConfig.Mode.TOPK;c.minLen=3;c.maxLen=5;c.k=3;c.alpha=alpha;c.lambda=lambda;
     assertSame(t,c,"D12 v="+v+" a="+alpha+" lambda="+lambda);
   }
  }
  Random rng=new Random(12458);
  for(int trial=0;trial<1500;trial++) {
   int n=8+rng.nextInt(8);double[] a=new double[n],u=new double[n];
   for(int i=0;i<n;i++){a[i]=rng.nextInt(6);u[i]=rng.nextInt(4)==0?0:rng.nextInt(4);}
   TimeSeries ts=new TimeSeries("random",a,u);
   MinerConfig c=new MinerConfig();c.mode=trial%2==0?MinerConfig.Mode.TOPK:MinerConfig.Mode.THRESHOLD;
   c.minLen=2;c.maxLen=Math.min(6,n);c.k=1+rng.nextInt(8);c.minSupport=1+rng.nextInt(2);
   c.minUtility=rng.nextInt(6);c.alpha=rng.nextDouble();c.lambda=rng.nextDouble()*0.1;
   c.minStability=trial%4==0?0.4:0;
   assertSame(ts,c,"trial="+trial);
  }
  System.out.println("REGRESSION PASSED: 1524 oracle-vs-cached-growth-vs-uncached-growth-vs-noRUOB scenarios");
 }
}
