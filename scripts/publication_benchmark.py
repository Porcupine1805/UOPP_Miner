"""Sequential internal benchmark: warm JVM, randomized order, RSS, retained failures."""
import argparse,csv,hashlib,json,math,os,platform,random,re,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path
import psutil
csv.field_size_limit(1 << 30)  # occurrence CSV fields can contain millions of starts
ROOT=Path(__file__).resolve().parents[1]

def java_executable():
 """Bypass Oracle's javapath launcher, which spawns an unmeasured JVM child on Windows."""
 settings=subprocess.run(['java','-XshowSettings:properties','-version'],capture_output=True,text=True,check=True)
 match=re.search(r'^\s*java\.home\s*=\s*(.+)$',settings.stderr+'\n'+settings.stdout,re.M)
 if not match:raise RuntimeError('Cannot resolve actual java.home for process memory measurement')
 binary=Path(match.group(1).strip())/'bin'/('java.exe' if os.name=='nt' else 'java')
 if not binary.is_file():raise RuntimeError('Actual JVM binary is missing: '+str(binary))
 return str(binary)

def sha256(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()

def write_json(path,value):
 path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

def write_rows(path,rows):
 if not rows:return
 keys=list(dict.fromkeys(k for r in rows for k in r))
 with path.open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(rows)

def artifact_path(base,row,kind='pattern'):
 """Resolve retained attempt outputs as well as legacy canonical files."""
 defaults={'pattern':('patterns','.csv'),'metrics':('metrics','.csv'),'log':('logs','.log')}
 folder,suffix=defaults[kind]
 field={'pattern':'pattern_file','metrics':'metrics_file','log':'log_file'}[kind]
 path=(Path(base)/(row.get(field) or f"{folder}/{row['run_id']}{suffix}")).resolve()
 if not path.is_relative_to(Path(base).resolve()):raise ValueError('Artifact path escapes batch directory')
 return path

def monitor(cmd,cwd,log_path,timeout,poll_seconds):
 start=time.monotonic();rss=0;samples=0
 method='windows_os_peak_working_set' if os.name=='nt' else 'sampled_process_rss'
 with log_path.open('w',encoding='utf-8') as log:
  log.write('command_json: '+json.dumps(cmd)+'\n');log.flush()
  proc=subprocess.Popen(cmd,cwd=cwd,stdout=log,stderr=subprocess.STDOUT)
  observed=psutil.Process(proc.pid);status='OK'
  while True:
   try:
    info=observed.memory_info();rss=max(rss,getattr(info,'peak_wset',info.rss),info.rss);samples+=1
    if observed.children():raise RuntimeError('Unexpected JVM child process; RSS would be incomplete')
   except (psutil.NoSuchProcess,psutil.AccessDenied):pass
   if proc.poll() is not None:break
   if time.monotonic()-start>=timeout:status='TIMEOUT';proc.kill();break
   time.sleep(poll_seconds)
  code=proc.wait()
  if status=='OK' and code!=0:status='FAILED'
  elapsed=time.monotonic()-start
  log.write(f'\nstatus: {status}\nexit_code: {code}\nwall_seconds: {elapsed}\n')
 return dict(status=status,exit_code=code,wall_seconds=elapsed,peak_process_rss_mb=rss/1024**2,
             rss_method=method,rss_samples=samples,rss_poll_ms=poll_seconds*1000)

def compare_patterns(reference,compared):
 with reference.open(newline='',encoding='utf-8') as f:left=list(csv.DictReader(f))
 with compared.open(newline='',encoding='utf-8') as f:right=list(csv.DictReader(f))
 if len(left)!=len(right):return 'COUNT_MISMATCH'
 for a,b in zip(left,right):
  for k in ('pattern','support','length','occurrence_starts_1based'):
   if a[k]!=b[k]:return 'MISMATCH_'+k
  for k in ('utility_score','stability','score','ruob'):
   if not math.isclose(float(a[k]),float(b[k]),rel_tol=1e-10,abs_tol=1e-8):return 'MISMATCH_'+k
 return 'PASS'

def argument_parser():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--datasets',nargs='+',required=True);p.add_argument('--outdir',default='results/publication_benchmark')
 p.add_argument('--profile',choices=['smoke','standard','large'],default='standard')
 p.add_argument('--miners',nargs='+',choices=['growth','nobound','window-utility','window-frequency','window-recency','window-stability'])
 p.add_argument('--repeats',type=int,default=5);p.add_argument('--warmups',type=int,default=2)
 p.add_argument('--timeout',type=float,default=1200);p.add_argument('--java-heap',default='4g')
 p.add_argument('--java-initial-heap',default='256m');p.add_argument('--seed',type=int,default=42)
 p.add_argument('--order-seed',type=int,default=20261014)
 p.add_argument('--utility',choices=['external','constant','delta','magnitude','synthetic'],default='external')
 for name,default in [('max-len',5),('min-len',3),('min-support',3),('k',20)]:p.add_argument('--'+name,type=int,default=default)
 for name,default in [('min-utility',0),('min-stability',0),('lambda-decay',0),('alpha',1),('sigma',1),('rho',0),('rss-poll-ms',10)]:p.add_argument('--'+name,type=float,default=default)
 p.add_argument('--include-naive',action='store_true');p.add_argument('--include-uncached',action='store_true')
 p.add_argument('--strict-missing',action='store_true',help='Compatibility flag; missing input always fatal')
 p.add_argument('--resume',action='store_true',help='Validate and reuse successful measurements; retry only unfinished/failed runs')
 return p

def main():
 p=argument_parser();a=p.parse_args()
 if a.repeats<1 or a.warmups<0 or a.max_len<a.min_len or a.min_len<2 or a.timeout<=0 or a.rss_poll_ms<=0:p.error('Invalid configuration')
 def resolve(s):
  q=Path(s);return q.resolve() if q.is_absolute() else (ROOT/q).resolve()
 base=resolve(a.outdir)
 if a.resume and base.exists() and any(base.iterdir()):
  from resume_publication_benchmark import resume_main
  return resume_main(a)
 if base.exists() and any(base.iterdir()):p.error('Use a new or empty output directory to preserve existing measurements')
 paths=[resolve(s) for s in a.datasets]
 if len({q.stem for q in paths})!=len(paths):p.error('Dataset stems must be unique')
 inventory=[]
 for q in paths:
  if not q.is_file():p.error('Missing actual dataset: '+str(q))
  with q.open(newline='',encoding='utf-8-sig') as f:
   reader=csv.DictReader(f)
   if not reader.fieldnames or 'value' not in reader.fieldnames:p.error('Input requires value column: '+str(q))
   n=sum(1 for r in reader if r.get('value','').strip())
  if a.include_naive and n>10000:p.error('Oracle restricted to <=10000 rows')
  provenance_path=q.with_suffix('.provenance.json')
  provenance=json.loads(provenance_path.read_text(encoding='utf-8')) if provenance_path.is_file() else None
  digest=sha256(q)
  if provenance and provenance.get('output_sha256') not in (None,digest):p.error('Provenance checksum mismatch: '+str(q))
  inventory.append(dict(path=str(q),dataset=q.stem,n=n,sha256=digest,provenance=provenance,max_len_effective=min(a.max_len,n)))
 base.mkdir(parents=True,exist_ok=True)
 for folder in ['patterns','logs','metrics']:(base/folder).mkdir()
 write_json(base/'data_manifest.json',inventory)
 subprocess.run(['cmd','/d','/c',str(ROOT/'build.bat')] if os.name=='nt' else ['bash',str(ROOT/'build.sh')],cwd=ROOT,check=True)
 java_bin=java_executable()
 j=subprocess.run([java_bin,'-version'],capture_output=True,text=True)
 files=[q for d in ['src','scripts','config'] for q in (ROOT/d).rglob('*') if q.is_file() and q.suffix in ['.java','.py','.csv','.sh']]
 files += [ROOT/n for n in ['build.bat','build.sh','requirements.txt']]
 write_json(base/'source_manifest.json',{str(q.relative_to(ROOT)):sha256(q) for q in sorted(files)})
 meta=dict(timestamp_utc=datetime.now(timezone.utc).isoformat(),os=platform.platform(),python=sys.version,
           java=j.stderr or j.stdout,java_executable=java_bin,processor=platform.processor(),architecture=platform.machine(),
           cpu_physical=psutil.cpu_count(logical=False),cpu_logical=psutil.cpu_count(),ram_bytes=psutil.virtual_memory().total,
           psutil_version=psutil.__version__,argv=sys.argv,configuration=vars(a),jar_sha256=sha256(ROOT/'build/uopp.jar'),
           warning='Internal implementations only; author algorithms require a separate native-task protocol.',
           timing='runtime_ms includes mining, cache construction and occurrence reconstruction. wall includes load, warmups and CSV output.',
           memory='Whole process lifetime peak working set on Windows; sampled RSS on other OS. Includes warmups and output.',
           warmup='Fixed count in the measured JVM; JIT convergence is not established.')
 write_json(base/'environment.json',meta)
 miners=a.miners or (['growth','nobound','window-utility','window-frequency'] if a.profile=='smoke' else
                    ['growth','nobound','window-utility','window-frequency','window-recency','window-stability'])
 if a.include_naive:miners=['naive']+miners
 if a.include_uncached:miners=miners+['growth-uncached']
 if len(set(miners))!=len(miners):p.error('Duplicate miner labels')
 jobs=[];rng=random.Random(a.order_seed)
 for rep in range(1,a.repeats+1):
  block=[(q,rep,m) for q in paths for m in miners];rng.shuffle(block);jobs.extend(block)
 write_json(base/'schedule.json',[[q.stem,rep,m] for q,rep,m in jobs])
 rows=[]
 for index,(q,rep,label) in enumerate(jobs,1):
  stem=f'{q.stem}__{label}__r{rep:02d}';out=base/'patterns'/(stem+'.csv');metric=base/'metrics'/(stem+'.csv')
  cmd=[java_bin,'-Xms'+a.java_initial_heap,'-Xmx'+a.java_heap,'-cp',str(ROOT/'build/classes'),'org.uopp.cli.Main',
       '--input',str(q),'--utility',a.utility,'--miner','growth' if label=='growth-uncached' else label,'--mode','topk',
       '--k',str(a.k),'--minLen',str(a.min_len),'--maxLen',str(a.max_len),'--minSupport',str(a.min_support),
       '--minUtility',str(a.min_utility),'--minStability',str(a.min_stability),'--lambda',str(a.lambda_decay),
       '--alpha',str(a.alpha),'--seed',str(a.seed),'--sigma',str(a.sigma),'--rho',str(a.rho),'--warmups',str(a.warmups),
       '--boundCache','false' if label=='growth-uncached' else 'true','--out',str(out),'--summary',str(metric)]
  print(f'RUN {index}/{len(jobs)} {stem}',flush=True)
  row=dict(run_id=stem,dataset=q.stem,miner_label=label,repetition=rep,schedule_index=index,
           utility_model=a.utility,utility_seed=a.seed,warmups=a.warmups,min_len=a.min_len,min_stability=a.min_stability,sigma=a.sigma,rho=a.rho)
  row.update(monitor(cmd,ROOT,base/'logs'/(stem+'.log'),a.timeout,a.rss_poll_ms/1000))
  if row['status']=='OK' and metric.exists() and out.exists():
   with metric.open(newline='',encoding='utf-8') as f:metrics=list(csv.DictReader(f))
   if len(metrics)!=1:row['status']='INVALID_METRICS'
   else:row.update(metrics[0]);row['pattern_sha256']=sha256(out)
  elif row['status']=='OK':row['status']='MISSING_OUTPUT'
  rows.append(row);write_rows(base/'runs.csv',rows)
 successful=[r for r in rows if r['status']=='OK'];write_rows(base/'summary.csv',successful)
 comparisons=[];lookup={(r['dataset'],r['repetition'],r['miner_label']):r for r in rows}
 for q in paths:
  for rep in range(1,a.repeats+1):
   ref=lookup.get((q.stem,rep,'growth'))
   if not ref:continue
   for label in ['nobound','window-utility','naive','growth-uncached']:
    cur=lookup.get((q.stem,rep,label))
    if not cur:continue
    status='NOT_COMPARABLE_FAILED_RUN'
    if ref['status']==cur['status']=='OK':status=compare_patterns(base/'patterns'/(ref['run_id']+'.csv'),base/'patterns'/(cur['run_id']+'.csv'))
    comparisons.append(dict(dataset=q.stem,repetition=rep,compared=label,status=status))
 write_rows(base/'correctness.csv',comparisons)
 write_json(base/'completion.json',dict(scheduled=len(jobs),ok=len(successful),comparisons=len(comparisons),comparison_failures=sum(c['status']!='PASS' for c in comparisons)))
 if len(successful)!=len(jobs) or any(c['status']!='PASS' for c in comparisons):raise SystemExit('INCOMPLETE OR INCORRECT; inspect retained runs.csv/correctness.csv')
 print('RESULTS:',base,flush=True)

if __name__=='__main__':main()
