package org.uopp.test;

import org.uopp.core.*;
import java.nio.file.*;
import java.io.*;
import java.util.*;
import java.math.*;

/** Independent pairwise ranks and BigDecimal window sums. Does not call production scoring in its oracle. */
public final class Audit1000Test {
 static final MathContext MC=MathContext.DECIMAL128;
 static final String[] METHODS={"naive","growth","uncached","nobound","window-utility","window-frequency","window-recency","window-stability","frequency","recency","stability"};
 static PrintWriter rows,examples;static long checks=0,failed=0;static Set<String> exampleKeys=new HashSet<>();
 static String id;static double[] x,u;static long datasets=0,algorithms=0,propertyChecks=0,stabilityWitnesses=0;
 record Ref(Pattern p,List<Integer> starts,double utility,double stability,double score,double ruob,double recency){}
 static Pattern rank(double[] a,int s,int m){int[] r=new int[m];for(int i=0;i<m;i++){r[i]=1;for(int j=0;j<m;j++){if(i!=j&&a[s+i]==a[s+j])return null;if(a[s+j]<a[s+i])r[i]++;}}return new Pattern(r);}
 static double exactSum(double[] a,int s,int m){BigDecimal b=BigDecimal.ZERO;for(int i=s;i<s+m;i++)b=b.add(new BigDecimal(a[i]));return b.doubleValue();}
 static double weight(int s,int m,double lambda){BigDecimal b=BigDecimal.ZERO;for(int j=s;j<s+m;j++)b=b.add(new BigDecimal(u[j]));double avg=b.divide(BigDecimal.valueOf(m),MC).doubleValue();return Math.exp(-lambda*(x.length-s-m))*avg;}
 static double stability(List<Integer> s){if(s.size()<3)return 0;long sum=0,sq=0;for(int i=1;i<s.size();i++){long d=s.get(i)-s.get(i-1);sum+=d;sq+=d*d;}BigInteger v=BigInteger.valueOf(sq).multiply(BigInteger.valueOf(s.size()-1)).subtract(BigInteger.valueOf(sum).pow(2));return 1/(1+Math.sqrt(v.doubleValue())/sum);}
 static List<Ref> inventory(MinerConfig c){Map<Pattern,List<Integer>> occ=new TreeMap<>();for(int m=2;m<=c.maxLen;m++)for(int s=0;s+m<=x.length;s++){Pattern p=rank(x,s,m);if(p!=null)occ.computeIfAbsent(p,k->new ArrayList<>()).add(s);}
  List<Ref> all=new ArrayList<>();for(var e:occ.entrySet()){int m=e.getKey().length();double util=0,bound=0,rec=0;for(int s:e.getValue()){util+=weight(s,m,c.lambda);rec+=Math.exp(-c.lambda*(x.length-s-m));double best=0;for(int len=m;len<=c.maxLen&&s+len<=x.length;len++)best=Math.max(best,weight(s,len,c.lambda));bound+=best;}double st=stability(e.getValue());all.add(new Ref(e.getKey(),e.getValue(),util,st,util*(c.alpha+(1-c.alpha)*st),bound,rec));}return all;}
 static double objective(Ref r,String m){return switch(m){case "frequency","window-frequency"->r.starts.size();case "recency","window-recency"->r.recency;case "stability","window-stability"->r.stability;default->r.score;};}
 static List<Ref> expected(List<Ref> all,MinerConfig c,String method){List<Ref> a=new ArrayList<>();for(Ref r:all)if(r.p.length()>=c.minLen&&r.starts.size()>=c.minSupport&&r.utility>=c.minUtility&&r.stability>=c.minStability)a.add(r);if(c.mode==MinerConfig.Mode.THRESHOLD){a.sort(Comparator.comparing(r->r.p));return a;}a.sort((r,t)->{int q=Double.compare(objective(t,method),objective(r,method));if(q!=0)return q;q=Integer.compare(t.starts.size(),r.starts.size());return q!=0?q:r.p.compareTo(t.p);});return a.size()>c.k?new ArrayList<>(a.subList(0,c.k)):a;}
 static MinerConfig copy(MinerConfig c){MinerConfig d=new MinerConfig();d.mode=c.mode;d.minLen=c.minLen;d.maxLen=c.maxLen;d.minSupport=c.minSupport;d.minUtility=c.minUtility;d.minStability=c.minStability;d.k=c.k;d.alpha=c.alpha;d.lambda=c.lambda;return d;}
 static List<PatternStats> actual(TimeSeries ts,MinerConfig c,String method){MinerConfig d=copy(c);return switch(method){case "naive"->new NaiveUOPPMiner(ts,d).mine().patterns;case "growth"->new UOPPGrowthMiner(ts,d).mine().patterns;case "uncached"->{d.cacheUtilityBound=false;yield new UOPPGrowthMiner(ts,d).mine().patterns;}case "nobound"->{d.useUtilityBound=false;yield new UOPPGrowthMiner(ts,d).mine().patterns;}case "frequency","recency","stability"->SelectionBaselines.mine(ts,d,method).patterns;default->WindowBaselineMiner.mine(ts,d,method).patterns;};}
 static boolean close(double a,double b){return Double.isFinite(a)&&Double.isFinite(b)&&(a==b||Math.abs(a-b)<=1e-11*Math.max(Math.abs(a),Math.abs(b)));}
 static void check(boolean ok,String scenario,String type,String method,String message){checks++;if(!ok){failed++;String key=type+":"+method;if(exampleKeys.add(key))examples.println(id+"\t"+scenario+"\t"+key+"\t"+message);}rows.println(id+","+scenario+","+type+","+method+","+(ok?"PASS":"FAIL")+",\""+message.replace("\"","\"\"").replace('\n',' ')+"\"");}
 static void compare(List<Ref> a,List<PatternStats> b,String sc,String method){String err="";if(a.size()!=b.size())err="size expected="+a.size()+" actual="+b.size();else for(int i=0;i<a.size();i++){Ref e=a.get(i);PatternStats v=b.get(i);if(!e.p.equals(v.pattern)||!e.starts.equals(v.starts)||!close(e.utility,v.utilityScore)||!close(e.stability,v.stability)||!close(e.score,v.score)||!close(e.ruob,v.ruob)){err="rank="+i+" expected="+e.p+" actual="+v.pattern+" U="+e.utility+"/"+v.utilityScore+" St="+e.stability+"/"+v.stability+" Q="+e.score+"/"+v.score+" RUOB="+e.ruob+"/"+v.ruob;break;}}check(err.isEmpty(),sc,"algorithm",method,err);algorithms++;}
 static void invalid(Runnable f,String type){boolean rejected=false;try{f.run();}catch(IllegalArgumentException expected){rejected=true;}catch(Throwable unexpected){}check(rejected,"API",type,"public-api","");}
 static void properties(TimeSeries ts,MinerConfig c,List<Ref> all,String sc){
  for(int s=0;s<x.length;s++)for(int m=1;s+m<=x.length;m++){double a=ts.utilitySum(s,m),b=exactSum(u,s,m);check(close(a,b),sc,"window_sum","formula","s="+s+" len="+m+" expected="+b+" actual="+a);propertyChecks++;}
  for(Ref r:all){Pattern p=RankEncoder.encode(x,r.starts.get(0),r.p.length());check(r.p.equals(p),sc,"pairwise_rank","formula","");double bound=Scoring.remainingUtilityOrderBound(ts,r.starts,r.p.length(),c.maxLen,c.lambda);check(close(bound,r.ruob),sc,"RUOB_formula","formula","expected="+r.ruob+" actual="+bound);check(r.score<=r.utility+Math.ulp(r.utility)*4&&r.utility<=r.ruob+Math.ulp(r.ruob)*4,sc,"score_bound_chain","oracle","");
   for(Ref child:all){if(child.p.length()<r.p.length())continue;double[] prefix=new double[r.p.length()];for(int j=0;j<prefix.length;j++)prefix[j]=child.p.get(j);if(!r.p.equals(rank(prefix,0,prefix.length)))continue;check(r.starts.containsAll(child.starts),sc,"occurrence_inheritance","oracle","");check(child.starts.size()<=r.starts.size(),sc,"support_antimonotonicity","oracle","");check(child.utility<=bound+Math.ulp(Math.max(bound,child.utility))*8,sc,"descendant_RUOB","formula","parent="+r.p+" child="+child.p);if(child.stability>r.stability)stabilityWitnesses++;}
  }
 }
 static void apiChecks(){
  invalid(()->{MinerConfig c=new MinerConfig();c.maxLen=2;c.k=0;SelectionBaselines.mine(new TimeSeries("api",new double[]{1,2},new double[]{1,1}),c,"frequency");},"selection_invalid_k");
  invalid(()->{MinerConfig c=new MinerConfig();c.maxLen=2;WindowBaselineMiner.mine(new TimeSeries("api",new double[]{1,1},new double[]{1,1}),c,"window-invalid");},"unknown_empty_objective");
  invalid(()->new Pattern(new int[]{1,1}),"invalid_permutation");
  invalid(()->RankEncoder.encode(new double[]{1,Double.NaN},0,2),"rank_nonfinite");
  check(Arrays.stream(TimeSeries.class.getFields()).noneMatch(f->f.getType()==double[].class),"API","immutable_public_arrays","public-api","");
  check(close(Scoring.stability(List.of(0,2,4)),1),"API","regular_gap_stability","formula","");
  check(close(Scoring.stability(List.of(0,1,4)),2.0/3),"API","irregular_gap_stability","formula","");
  check(Scoring.stability(List.of(0,1))==0,"API","few_occurrences_stability","formula","");
  for(double bad:new double[]{Double.NaN,Double.POSITIVE_INFINITY,-1}){
   invalid(()->{MinerConfig c=new MinerConfig();c.maxLen=2;c.lambda=bad;c.validate(2);},"invalid_lambda");
   invalid(()->new TimeSeries("invalid",new double[]{1,2},new double[]{1,bad}),"invalid_utility");
  }
 }
 public static void main(String[] args)throws Exception{
  Path corpus=Path.of(args[0]),out=Path.of(args[1]);Files.createDirectories(out);rows=new PrintWriter(Files.newBufferedWriter(out.resolve("checks.csv")));examples=new PrintWriter(Files.newBufferedWriter(out.resolve("first_failures.tsv")));rows.println("dataset,scenario,check,algorithm,status,detail");
  List<Path> files;try(var stream=Files.list(corpus)){files=stream.filter(p->p.getFileName().toString().matches("case_[0-9]{4}\\.csv")).sorted().toList();}if(files.size()!=1000)throw new AssertionError("Expected exactly 1000 datasets");
  for(Path file:files){id=file.getFileName().toString();List<String> lines=Files.readAllLines(file);x=new double[lines.size()-1];u=new double[x.length];for(int j=0;j<x.length;j++){String[] a=lines.get(j+1).split(",");x[j]=Double.parseDouble(a[0]);u[j]=Double.parseDouble(a[1]);}TimeSeries ts=CsvIO.readSeries(file,"external",42,1,0);datasets++;
   for(int scenario=0;scenario<6;scenario++){MinerConfig c=new MinerConfig();c.maxLen=Math.min(6,x.length);c.minLen=scenario==3?Math.min(3,c.maxLen):2;c.mode=(scenario==0||scenario==2||scenario==5)?MinerConfig.Mode.THRESHOLD:MinerConfig.Mode.TOPK;c.k=scenario==4?1:1+(int)(datasets%7);c.minSupport=scenario==3?2:1;c.alpha=new double[]{1,0,.35,.6,1,.5}[scenario];c.lambda=new double[]{0,.03,.1,.15,0,1}[scenario];c.minStability=scenario==3?.5:0;c.minUtility=scenario==2?1e-13:0;String sc="config_"+scenario;List<Ref> inv=inventory(c);if(scenario==5&&!inv.isEmpty()){double boundary=inv.get(0).utility;c.minUtility=datasets%3==0?Math.nextUp(boundary):datasets%3==1?boundary:Math.max(0,Math.nextDown(boundary));}if(scenario==0)properties(ts,c,inv,sc);
    for(Ref ref:inv){try{PatternStats st=Scoring.stats(ts,ref.p,ref.starts,c);check(close(ref.utility,st.utilityScore)&&close(ref.stability,st.stability)&&close(ref.score,st.score)&&close(ref.ruob,st.ruob),sc,"independent_U_St_Q_RUOB","formula","pattern="+ref.p);}catch(Throwable ex){check(false,sc,"independent_U_St_Q_RUOB","formula",ex.toString());}}
    for(String method:METHODS){if(c.mode==MinerConfig.Mode.THRESHOLD&&!Set.of("naive","growth","uncached","nobound").contains(method))continue;try{compare(expected(inv,c,method),actual(ts,c,method),sc,method);}catch(Throwable ex){check(false,sc,"exception",method,ex.toString());algorithms++;}}
   }
   MinerConfig mc=new MinerConfig();mc.mode=MinerConfig.Mode.THRESHOLD;mc.maxLen=Math.min(6,x.length);List<Ref> base=inventory(mc);double[] scaledX=x.clone(),scaledU=u.clone();for(int j=0;j<x.length;j++){scaledX[j]*=2;scaledU[j]*=2;for(double lambda:new double[]{0,.03,1,1000}){double actualDecay=ts.decayAtEnd(j,lambda);double expectedDecay=Math.exp(-lambda*(x.length-1-j));check(close(actualDecay,expectedDecay),"decay","exp_weight_end_age","formula","");}}
   compare(expected(base,mc,"growth"),actual(new TimeSeries("x_scaled",scaledX,u),mc,"growth"),"metamorphic_x_times_2","growth");
   List<Ref> scaledRefs=new ArrayList<>();for(Ref r:base)scaledRefs.add(new Ref(r.p,r.starts,2*r.utility,r.stability,2*r.score,2*r.ruob,r.recency));compare(expected(scaledRefs,mc,"growth"),actual(new TimeSeries("u_scaled",x,scaledU),mc,"growth"),"metamorphic_u_times_2","growth");
   // Independent reduction and utility protocol properties.
   TimeSeries constant=new TimeSeries("constant",x,UtilityModels.constant(x));MinerConfig rc=new MinerConfig();rc.mode=MinerConfig.Mode.THRESHOLD;rc.maxLen=Math.min(6,x.length);for(PatternStats st:new UOPPGrowthMiner(constant,rc).mine().patterns)check(close(st.utilityScore,st.support),"reduction","U1_lambda0_equals_support","formula","");
   for(String model:List.of("delta","magnitude","synthetic")){try{double[] v=switch(model){case "delta"->UtilityModels.deltaRisk(x);case "magnitude"->UtilityModels.robustMagnitude(x);default->UtilityModels.synthetic(x,20261015,1,.4);};double sum=0;boolean ok=true;for(double z:v){ok&=Double.isFinite(z)&&z>=0;sum+=z;}check(ok&&close(sum/v.length,1),"utility","normalized_mean_one",model,"");}catch(Throwable ex){check(false,"utility","exception",model,ex.toString());}}
   if(datasets%100==0){rows.flush();System.out.println("AUDIT "+datasets+"/1000 checks="+checks+" failures="+failed);}
  }
  apiChecks();rows.close();examples.close();String json="{\"datasets\":"+datasets+",\"checks\":"+checks+",\"failed_checks\":"+failed+",\"algorithm_comparisons\":"+algorithms+",\"stability_increase_witnesses\":"+stabilityWitnesses+"}";Files.writeString(out.resolve("summary.json"),json);System.out.println(json);
 }
}
