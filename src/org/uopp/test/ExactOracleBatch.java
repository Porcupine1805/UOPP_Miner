package org.uopp.test;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.uopp.core.*;
import org.uopp.cli.Main;

/** Consume expected patterns/starts/rationals produced by an independent Python oracle. */
public final class ExactOracleBatch {
    public static void main(String[] args)throws Exception {
        Path tasks=Path.of(args[0]),out=Path.of(args[1]);
        String[] methods=args[2].split(",");int checks=0,failures=0;
        try(var reader=Files.newBufferedReader(tasks);var writer=Files.newBufferedWriter(out)) {
            writer.write("dataset,scenario,method,status,detail\n");
            String line;
            while((line=reader.readLine())!=null) {
                String[] f=line.split("\\t",-1);
                TimeSeries ts=CsvIO.readSeries(Path.of(f[0]),"external",42,1,0);
                MinerConfig c=new MinerConfig();c.arithmetic=MinerConfig.Arithmetic.EXACT_RATIONAL;c.cacheUtilityBound=false;
                c.minLen=Integer.parseInt(f[2]);c.maxLen=Integer.parseInt(f[3]);c.minSupport=Integer.parseInt(f[4]);
                c.k=Integer.parseInt(f[5]);c.minUtility=Double.parseDouble(f[6]);
                c.mode=MinerConfig.Mode.valueOf(f[7]);
                String[] patterns=f[8].isEmpty()?new String[0]:f[8].split(";");
                String[] starts=f[9].split(";",-1),scores=f[10].split(";",-1),bounds=f[11].split(";",-1);
                for(String method:methods) {
                    checks++;String detail="";
                    try {
                        c.useUtilityBound=!method.equals("nobound");
                        List<PatternStats> actual=Main.mine(ts,c,method).patterns;
                        if(actual.size()!=patterns.length)detail="size expected="+patterns.length+" actual="+actual.size();
                        else for(int i=0;i<actual.size();i++) {
                            PatternStats st=actual.get(i);
                            String location=String.join(":",st.starts.stream().map(String::valueOf).toList());
                            if(!st.pattern.toString().equals(patterns[i])||!location.equals(starts[i])
                                    ||!st.exactScore.toString().equals(scores[i])||!st.exactRuob.toString().equals(bounds[i])) {
                                detail="rank="+i+" expected="+patterns[i]+" actual="+st.pattern;break;
                            }
                        }
                    } catch(Throwable ex){detail=ex.toString();}
                    if(!detail.isEmpty())failures++;
                    writer.write(ts.name+","+f[1]+","+method+","+(detail.isEmpty()?"PASS":"FAIL")+",\""+detail.replace("\"","\"\"")+"\"\n");
                }
                if(checks%400==0)System.out.println("EXACT ORACLE checks="+checks+" failures="+failures);
            }
        }
        System.out.println("Exact oracle completed: checks="+checks+" failures="+failures);
        if(failures!=0)throw new AssertionError("Exact oracle mismatches: "+failures);
    }
}
