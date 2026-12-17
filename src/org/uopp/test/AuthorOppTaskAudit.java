package org.uopp.test;

import java.nio.file.*;
import java.util.*;
import org.uopp.cli.Main;
import org.uopp.core.*;

/** Same-task binary64 mapping check, deliberately using the disclosed shared scorer. */
public final class AuthorOppTaskAudit {
    public static void main(String[] args)throws Exception {
        List<Path> files;try(var stream=Files.list(Path.of(args[0]))) {
            files=stream.filter(p->p.getFileName().toString().matches("case_[0-9]{4}\\.csv")).sorted().toList();
        }
        int checks=0,failures=0;
        try(var writer=Files.newBufferedWriter(Path.of(args[1]))) {
            writer.write("dataset,scenario,status,detail\n");
            for(Path path:files) {
                TimeSeries ts=CsvIO.readSeries(path,"external",42,1,0);
                for(int scenario=0;scenario<3;scenario++) {
                    MinerConfig c=new MinerConfig();c.maxLen=Math.min(8,ts.length());
                    c.alpha=new double[]{1,.5,0}[scenario];c.lambda=new double[]{0,.03,.1}[scenario];
                    c.minSupport=scenario==1?2:1;c.minStability=scenario==1?.3:0;
                    c.minUtility=scenario==1?1e-12:0;c.k=scenario==2?7:1;
                    c.mode=scenario==0?MinerConfig.Mode.THRESHOLD:MinerConfig.Mode.TOPK;
                    String detail="";
                    try {
                        var expected=Main.mine(ts,c,"naive").patterns;
                        var actual=Main.mine(ts,c,"author-opp").patterns;
                        if(expected.size()!=actual.size())detail="size "+expected.size()+"/"+actual.size();
                        else for(int i=0;i<actual.size();i++) {
                            var e=expected.get(i);var a=actual.get(i);
                            if(!e.pattern.equals(a.pattern)||!e.starts.equals(a.starts)
                                    ||Double.compare(e.utilityScore,a.utilityScore)!=0||Double.compare(e.stability,a.stability)!=0
                                    ||Double.compare(e.score,a.score)!=0||Double.compare(e.ruob,a.ruob)!=0) {
                                detail="rank="+i+" expected="+e.pattern+" actual="+a.pattern;break;
                            }
                        }
                    }catch(Throwable ex){detail=ex.toString();}
                    checks++;if(!detail.isEmpty())failures++;
                    writer.write(path.getFileName()+","+scenario+","+(detail.isEmpty()?"PASS":"FAIL")+",\""+detail.replace("\"","\"\"")+"\"\n");
                }
                if(checks%300==0)System.out.println("AUTHOR TASK checks="+checks+" failures="+failures);
            }
        }
        System.out.println("Author-derived binary64 task mapping: "+checks+" checks, "+failures+" failures");
        if(failures>0)throw new AssertionError("Adapter mismatch");
    }
}
