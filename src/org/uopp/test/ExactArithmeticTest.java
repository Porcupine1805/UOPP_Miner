package org.uopp.test;

import java.math.BigInteger;
import java.util.*;
import org.uopp.core.*;

public final class ExactArithmeticTest {
    private static void check(boolean value,String message){if(!value)throw new AssertionError(message);}
    public static void main(String[] args) {
        check(ExactRational.fromDouble(0.1).toString().equals("3602879701896397/36028797018963968"),"0.1 binary input");
        check(ExactRational.fromDouble(Double.MIN_VALUE).denominator.equals(BigInteger.ONE.shiftLeft(1074)),"subnormal");
        check(ExactRational.fromDouble(-0.0).toString().equals("0/1"),"signed zero");
        ExactRational a=new ExactRational(BigInteger.ONE,BigInteger.valueOf(3));
        check(a.add(a).add(a).toString().equals("1/1"),"nonterminating decimal rational");
        Random random=new Random(20261016);int comparisons=0;
        for(int trial=0;trial<60;trial++) {
            int n=7+random.nextInt(8);double[] x=new double[n],u=new double[n];
            for(int i=0;i<n;i++){x[i]=random.nextInt(9);u[i]=switch(random.nextInt(5)){case 0->1e120;case 1->1e-120;case 2->Double.MIN_VALUE;default->random.nextInt(5);};}
            TimeSeries ts=new TimeSeries("exact",x,u);
            for(int k:new int[]{1,3,100000})for(double minimum:new double[]{0,Math.nextDown(1.0),1.0,Math.nextUp(1.0)}) {
                MinerConfig c=new MinerConfig();c.arithmetic=MinerConfig.Arithmetic.EXACT_RATIONAL;c.cacheUtilityBound=false;
                c.maxLen=Math.min(n,6);c.k=k;c.minUtility=minimum;
                List<PatternStats> expected=ExactRationalMiner.mine(ts,c,"window-utility").patterns;
                for(boolean bound:new boolean[]{true,false}) {
                    c.useUtilityBound=bound;
                    List<PatternStats> actual=ExactRationalMiner.mine(ts,c,bound?"growth":"nobound").patterns;
                    check(actual.size()==expected.size(),"size");
                    for(int j=0;j<actual.size();j++) {
                        PatternStats p=expected.get(j),q=actual.get(j);
                        check(p.pattern.equals(q.pattern)&&p.starts.equals(q.starts)&&p.exactScore.toString().equals(q.exactScore.toString())&&p.exactRuob.toString().equals(q.exactRuob.toString()),"cutoff/order/starts/bound");
                        check(q.exactScore.compareTo(q.exactRuob)<=0,"score bounded");
                    }
                    comparisons++;
                }
            }
        }
        MinerConfig unsupported=new MinerConfig();unsupported.arithmetic=MinerConfig.Arithmetic.EXACT_RATIONAL;unsupported.cacheUtilityBound=false;unsupported.alpha=.5;
        boolean rejected=false;try{unsupported.validate(8);}catch(IllegalArgumentException ex){rejected=true;}
        check(rejected,"reject unsupported exact stability factor");
        System.out.println("PASS ExactArithmeticTest: exact conversion, subnormals, rational equality, "+comparisons+" cutoff/threshold comparisons; alpha/lambda domain enforced");
    }
}
