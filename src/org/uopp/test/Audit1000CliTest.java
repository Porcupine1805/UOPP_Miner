package org.uopp.test;
import org.uopp.cli.Main;
import org.uopp.core.*;
import java.nio.file.*;
import java.io.*;
import java.util.*;

/** 1000 real CLI CSV round trips checked against the independent oracle and exact option values. */
public final class Audit1000CliTest {
 static List<String> csv(String s){List<String>a=new ArrayList<>();StringBuilder b=new StringBuilder();boolean q=false;for(int i=0;i<s.length();i++){char c=s.charAt(i);if(c=='"'){if(q&&i+1<s.length()&&s.charAt(i+1)=='"'){b.append('"');i++;}else q=!q;}else if(c==','&&!q){a.add(b.toString());b.setLength(0);}else b.append(c);}a.add(b.toString());return a;}
 public static void main(String[] args)throws Exception{
  Path data=Path.of(args[0]),out=Path.of(args[1]);Files.createDirectories(out);Path summary=out.resolve("cli_summary.csv");PrintStream stdout=System.out;int count=0;
  try(PrintWriter checks=new PrintWriter(Files.newBufferedWriter(out.resolve("cli_checks.csv")))){
   checks.println("dataset,status,patterns_checked");
   List<Path> files;try(var paths=Files.list(data)){files=paths.filter(p->p.getFileName().toString().matches("case_[0-9]{4}\\.csv")).sorted().toList();}
   if(files.size()!=1000)throw new AssertionError("expected exactly 1000 fixtures");
   for(Path file:files){List<String> input=Files.readAllLines(file);double[] x=new double[input.size()-1],u=x.clone();for(int i=0;i<x.length;i++){List<String> r=csv(input.get(i+1));x[i]=Double.parseDouble(r.get(0));u[i]=Double.parseDouble(r.get(1));}
    Path patterns=out.resolve(file.getFileName());
    try{System.setOut(new PrintStream(OutputStream.nullOutputStream()));Main.main(new String[]{"--input",file.toString(),"--utility","external","--miner","growth","--mode","topk","--k","5","--minLen","2","--maxLen","6","--minSupport","1","--minUtility","1e-13","--minStability","0.2","--lambda","0.03","--alpha","0.35","--warmups","0","--seed","20261015","--out",patterns.toString(),"--summary",summary.toString()});}finally{System.setOut(stdout);}
    Audit1000Test.x=x;Audit1000Test.u=u;MinerConfig c=new MinerConfig();c.maxLen=Math.min(6,x.length);c.k=5;c.alpha=.35;c.lambda=.03;c.minUtility=1e-13;c.minStability=.2;
    var expected=Audit1000Test.expected(Audit1000Test.inventory(c),c,"growth");List<String> lines=Files.readAllLines(patterns);
    if(lines.size()-1!=expected.size())throw new AssertionError("CLI pattern count "+file);
    for(int j=0;j<expected.size();j++){List<String> actual=csv(lines.get(j+1));var e=expected.get(j);if(!e.p().toString().equals(actual.get(3))||!Audit1000Test.close(e.utility(),Double.parseDouble(actual.get(6)))||!Audit1000Test.close(e.score(),Double.parseDouble(actual.get(8))))throw new AssertionError("CLI formula/rank "+file);}
    checks.println(file.getFileName()+",PASS,"+expected.size());count++;
   }
  }
  List<String> rows=Files.readAllLines(summary);List<String> header=csv(rows.get(0));if(rows.size()!=1001)throw new AssertionError("CLI summary rows");
  for(int i=1;i<rows.size();i++){List<String> r=csv(rows.get(i));if(Double.parseDouble(r.get(header.indexOf("min_utility")))!=1e-13||Double.parseDouble(r.get(header.indexOf("min_stability")))!=.2||Integer.parseInt(r.get(header.indexOf("min_len")))!=2||!r.get(header.indexOf("utility_seed")).equals("20261015"))throw new AssertionError("CSV configuration precision lost");}
  Path legacy=out.resolve("legacy_summary.csv");Files.writeString(legacy,"old,header\nunchanged,evidence\n");String before=Files.readString(legacy);boolean refused=false;
  try{MinerConfig c=new MinerConfig();c.maxLen=2;TimeSeries t=new TimeSeries("x",new double[]{1,2},new double[]{1,1});CsvIO.appendSummary(legacy,t,"growth",c,new UOPPGrowthMiner(t,c).mine());}catch(IOException expected){refused=true;}
  if(!refused||!before.equals(Files.readString(legacy)))throw new AssertionError("legacy summary silently corrupted");
  Files.writeString(out.resolve("summary.json"),"{\"datasets\":"+count+",\"CLI_pattern_and_metadata_passed\":"+count+",\"legacy_schema_preserved\":true}");System.out.println("PASS CLI datasets="+count+"; full configuration precision; legacy schema preserved");
 }
}
