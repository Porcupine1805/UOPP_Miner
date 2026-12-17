package org.uopp.test;

import org.uopp.core.*;
import java.nio.file.*;
import java.io.*;
import java.util.*;

/** Supplementary finite-domain audit. Reuses the independent oracle, not production scoring. */
public final class ExtendedAuditTest {
    static final String[] CORE = {"naive", "growth", "uncached", "nobound"};
    static PrintWriter rounding;
    static long mathematicalOrderDifferences=0;
    static void compareFullInventory(List<Audit1000Test.Ref> expected,List<PatternStats> actual,String scenario,String method) {
        // Full-inventory mode has no cutoff. Check exact membership and the documented
        // binary64 comparator separately from the high-precision oracle's ordering.
        Map<Pattern,Audit1000Test.Ref> refs=new HashMap<>();
        for(var r:expected)refs.put(r.p(),r);
        Set<Pattern> seen=new HashSet<>();
        boolean valid=expected.size()==actual.size(), different=false;
        for(int i=0;i<actual.size();i++) {
            var a=actual.get(i);var r=refs.get(a.pattern);
            valid &= seen.add(a.pattern) && r!=null;
            if(r!=null)valid &= r.starts().equals(a.starts)
                && Audit1000Test.close(r.utility(),a.utilityScore)
                && Audit1000Test.close(r.stability(),a.stability)
                && Audit1000Test.close(r.score(),a.score)
                && Audit1000Test.close(r.ruob(),a.ruob);
            if(i>0)valid &= PatternStats.BEST_FIRST.compare(actual.get(i-1),a)<=0;
            if(i<expected.size() && !expected.get(i).p().equals(a.pattern))different=true;
        }
        if(different){mathematicalOrderDifferences++;rounding.println(Audit1000Test.id+","+scenario+","+method+","+valid);}
        Audit1000Test.check(valid,scenario,"algorithm_binary64_full_inventory",method,
            different?"High-precision order differs; exact membership, per-pattern numerical error and binary64 ordering checked":"");
        Audit1000Test.algorithms++;
    }
    static void configuration(TimeSeries ts, MinerConfig c, String scenario) {
        var inv = Audit1000Test.inventory(c);
        for (var r : inv) {
            PatternStats actual = Scoring.stats(ts, r.p(), r.starts(), c);
            Audit1000Test.check(Audit1000Test.close(r.utility(), actual.utilityScore)
                && Audit1000Test.close(r.stability(), actual.stability)
                && Audit1000Test.close(r.score(), actual.score)
                && Audit1000Test.close(r.ruob(), actual.ruob), scenario, "independent_formula", "formula", r.p().toString());
        }
        String[] methods = c.mode == MinerConfig.Mode.THRESHOLD ? CORE : Audit1000Test.METHODS;
        for (String method : methods) {
            try {
                var expected=Audit1000Test.expected(inv,c,method);
                var actual=Audit1000Test.actual(ts,c,method);
                if(c.mode==MinerConfig.Mode.TOPK && c.k==100000 && Set.of("naive","growth","uncached","nobound","window-utility").contains(method))
                    compareFullInventory(expected,actual,scenario,method);
                else Audit1000Test.compare(expected,actual,scenario,method);
            } catch (Throwable ex) {
                Audit1000Test.check(false, scenario, "exception", method, ex.toString());
                Audit1000Test.algorithms++;
            }
        }
    }
    static void properties(TimeSeries ts, MinerConfig c) {
        for (int start=0;start<ts.length();start++) for (int len=1;start+len<=ts.length();len++) {
            Audit1000Test.check(Audit1000Test.close(ts.utilitySum(start,len),
                Audit1000Test.exactSum(Audit1000Test.u,start,len)), "property", "window_sum", "formula", "s="+start+" len="+len);
        }
        var inv = Audit1000Test.inventory(c);
        Map<Pattern,Audit1000Test.Ref> lookup = new HashMap<>();
        for (var ref:inv) lookup.put(ref.p(),ref);
        for (var child:inv) {
            for (int m=2;m<=child.p().length();m++) {
                double[] p = new double[m];
                for (int j=0;j<m;j++) p[j]=child.p().get(j);
                var parent=lookup.get(Audit1000Test.rank(p,0,m));
                boolean valid=parent!=null && parent.starts().containsAll(child.starts())
                    && child.utility()<=parent.ruob()+8*Math.ulp(Math.max(child.utility(),parent.ruob()));
                Audit1000Test.check(valid,"property","inheritance_descendant_RUOB","formula",child.p()+" prefix="+m);
            }
        }
        // Reversal preserves occurrence support and chronological gap CV, not decay-weighted utility.
        double[] reversed=Audit1000Test.x.clone();
        for(int j=0;j<reversed.length;j++) reversed[j]=Audit1000Test.x[reversed.length-1-j];
        double[] original=Audit1000Test.x;
        Audit1000Test.x=reversed;
        var rev=Audit1000Test.inventory(c);
        Audit1000Test.x=original;
        Map<Pattern,Audit1000Test.Ref> revMap=new HashMap<>();
        for(var r:rev) revMap.put(r.p(),r);
        for(var r:inv) {
            double[] p=new double[r.p().length()];
            for(int j=0;j<p.length;j++)p[j]=r.p().get(p.length-1-j);
            var other=revMap.get(Audit1000Test.rank(p,0,p.length));
            Audit1000Test.check(other!=null && other.starts().size()==r.starts().size()
                && Audit1000Test.close(other.stability(),r.stability()),"property","reversal_support_stability","oracle",r.p().toString());
        }
        // Defensive copies preserve the tree after callers mutate constructor arguments or returned copies.
        double[] xv=Audit1000Test.x.clone(), uv=Audit1000Test.u.clone();
        TimeSeries immutable=new TimeSeries("copy",xv,uv);
        double expected=immutable.utilitySum(0,uv.length);
        Arrays.fill(xv,Double.NaN);Arrays.fill(uv,-1);
        Arrays.fill(immutable.utilitiesCopy(),-1);Arrays.fill(immutable.valuesCopy(),Double.NaN);
        Audit1000Test.check(immutable.utilitySum(0,immutable.length())==expected,
            "property","defensive_copy","public-api","");
    }
    public static void main(String[] args) throws Exception {
        Path corpus=Path.of(args[0]), out=Path.of(args[1]);
        Files.createDirectories(out);
        Audit1000Test.rows=new PrintWriter(Files.newBufferedWriter(out.resolve("checks.csv")));
        Audit1000Test.examples=new PrintWriter(Files.newBufferedWriter(out.resolve("first_failures.tsv")));
        rounding=new PrintWriter(Files.newBufferedWriter(out.resolve("mathematical_order_differences.csv")));
        rounding.println("dataset,scenario,algorithm,binary64_contract_passed");
        Audit1000Test.rows.println("dataset,scenario,check,algorithm,status,detail");
        List<Path> files;
        try(var stream=Files.list(corpus)) {files=stream.filter(p->p.getFileName().toString().matches("case_[0-9]{4}\\.csv")).sorted().toList();}
        if(files.size()!=2048)throw new AssertionError("Expected exactly 2048 fixtures");
        for(Path file:files) {
            Audit1000Test.id=file.getFileName().toString();
            List<String> lines=Files.readAllLines(file);
            double[] x=new double[lines.size()-1],u=new double[x.length];
            for(int j=0;j<x.length;j++){String[] parts=lines.get(j+1).split(",");x[j]=Double.parseDouble(parts[0]);u[j]=Double.parseDouble(parts[1]);}
            Audit1000Test.x=x;Audit1000Test.u=u;Audit1000Test.datasets++;
            TimeSeries ts=CsvIO.readSeries(file,"external",42,1,0);
            for(int index=0;index<6;index++) {
                MinerConfig c=new MinerConfig();c.maxLen=Math.min(10,x.length);
                c.mode=index%2==0?MinerConfig.Mode.THRESHOLD:MinerConfig.Mode.TOPK;
                c.k=index==1?1:index==3?7:100000;
                c.minLen=index==3?Math.min(4,c.maxLen):2;
                c.minSupport=index==3?2:1;
                c.lambda=new double[]{0,0,.125,Math.log(2)/x.length,1000,0}[index];
                c.alpha=new double[]{1,0,.5,.6,1,1}[index];
                c.minStability=index==3?.5:0;
                c.minUtility=index==2?1e-13:0;
                configuration(ts,c,"config_"+index);
                if(index==0)properties(ts,c);
            }
            if(Audit1000Test.datasets%128==0){Audit1000Test.rows.flush();System.out.println("EXTENDED "+Audit1000Test.datasets+"/2048 failures="+Audit1000Test.failed);}
        }
        Audit1000Test.apiChecks();
        Audit1000Test.rows.close();Audit1000Test.examples.close();rounding.close();
        String result="{\"datasets\":"+Audit1000Test.datasets+",\"checks\":"+Audit1000Test.checks
            +",\"failed_checks\":"+Audit1000Test.failed+",\"algorithm_comparisons\":"+Audit1000Test.algorithms
            +",\"mathematical_order_disagreements\":"+mathematicalOrderDifferences
            +",\"scope\":\"Full-inventory checks use exact membership and binary64 ordering; high-precision order differences are explicitly retained, not claimed fixed.\"}";
        Files.writeString(out.resolve("summary.json"),result);
        System.out.println(result);
        if(Audit1000Test.failed!=0)throw new AssertionError("Failures retained in checks.csv");
    }
}
