"""Independent Fraction oracle: exact policy inventory, Top-K, thresholds and direct RUOB.

Does not certify the binary64/general alpha/lambda path or supply SOTA timings.
"""
from pathlib import Path
import argparse
import csv
from fractions import Fraction
import hashlib
import json
import math
import os
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]

def oracle(path):
    with path.open(encoding='utf-8-sig',newline='') as handle:rows=list(csv.DictReader(handle))
    x=[float(r['value']) for r in rows]
    u=[Fraction.from_float(float(r['utility'])) for r in rows]
    limit=min(10,len(x));found={};averages={}
    for m in range(2,limit+1):
        for s in range(len(x)-m+1):
            averages[s,m]=sum(u[s:s+m],Fraction())/m
            w=x[s:s+m]
            if len(set(w))!=m:continue
            # Independent pairwise ranks, not the Java encoder.
            p=tuple(1+sum(z<v for z in w) for v in w)
            found.setdefault(p,[]).append(s)
    result=[]
    for p,starts in found.items():
        m=len(p)
        score=sum((averages[s,m] for s in starts),Fraction())
        upper=sum((max(averages[s,j] for j in range(m,min(limit,len(x)-s)+1)) for s in starts),Fraction())
        assert score<=upper
        result.append(dict(pattern=p,starts=starts,score=score,bound=upper))
    return result,limit

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--outdir',type=Path,required=True)
    p.add_argument('--include-author',action='store_true')
    p.add_argument('--limit',type=int,default=2048,help='Use all 2048 for full audit; smaller limit is explicitly a smoke subset')
    a=p.parse_args();out=a.outdir.resolve()
    if out.exists():p.error('Choose a fresh output directory; preserve previous checks.')
    if not 1<=a.limit<=2048:p.error('limit must be 1..2048')
    corpus=ROOT/'data/audit_extended_2048_20261015'
    with (corpus/'manifest.csv').open(encoding='utf-8-sig',newline='') as handle:manifest=list(csv.DictReader(handle))
    assert len(manifest)==2048
    selected=manifest[:a.limit]
    if a.limit<2048:
        # Always retain the nine previously disagreeing fixtures in a smoke audit.
        extra={'case_'+str(i)+'.csv' for i in [1949,1958,1967,1976,1994,2003,2012,2021,2030]}
        selected=[r for r in manifest if r in selected or r['file'] in extra]
    for row in selected:
        assert hashlib.sha256((corpus/row['file']).read_bytes()).hexdigest()==row['sha256']
    out.mkdir(parents=True)
    with (out/'build.log').open('w',encoding='utf-8') as log:
        subprocess.run(['cmd','/d','/c',str(ROOT/'build.bat')] if os.name=='nt' else ['bash','build.sh'],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
    if a.include_author:
        with (out/'adapter_build.log').open('w',encoding='utf-8') as log:
            subprocess.run([sys.executable,'-X','utf8',str(ROOT/'completion_20261016/build_author_opp.py')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
    source_paths=list((ROOT/'src').rglob('*.java'))
    if a.include_author:source_paths+=list((ROOT/'external-baselines/author-derived-opp/java').rglob('*.java'))
    sources={str(s.relative_to(ROOT)):hashlib.sha256(s.read_bytes()).hexdigest() for s in source_paths}
    tasks=out/'oracle_tasks.tsv';count=0
    with tasks.open('w',encoding='utf-8',newline='') as writer:
        for index,row in enumerate(selected):
            path=corpus/row['file'];inventory,limit=oracle(path)
            cases=[('all',2,1,100000,0.,'TOPK'),('k1',2,1,1,0.,'TOPK'),
                   ('k7',2,1,7,0.,'TOPK'),('support2',min(3,limit),2,13,0.,'TOPK'),
                   ('threshold',2,1,100000,1.,'THRESHOLD')]
            if int(path.stem.split('_')[1])>=1900:
                cases += [('cutoff'+str(k),2,1,k,0.,'TOPK') for k in [12,13,17,20,21,22,23,24,25,26,29,30,33,34,35,36,39,40]]
                if inventory:
                    score=float(inventory[len(inventory)//2]['score'])
                    if math.isfinite(score):
                        cases += [('boundary'+str(i),2,1,7,max(0.,v),'TOPK') for i,v in enumerate([math.nextafter(score,-math.inf),score,math.nextafter(score,math.inf)]) if math.isfinite(v)]
            for name,minlen,support,k,minimum,mode in cases:
                eligible=[r for r in inventory if len(r['pattern'])>=minlen and len(r['starts'])>=support and r['score']>=Fraction.from_float(minimum)]
                eligible.sort(key=(lambda r:r['pattern']) if mode=='THRESHOLD' else lambda r:(-r['score'],-len(r['starts']),r['pattern']))
                if mode=='TOPK':eligible=eligible[:k]
                fields=[str(path),name,str(minlen),str(limit),str(support),str(k),repr(minimum),mode,
                        ';'.join('-'.join(map(str,r['pattern'])) for r in eligible),
                        ';'.join(':'.join(map(str,r['starts'])) for r in eligible),
                        ';'.join(str(r['score'].numerator)+'/'+str(r['score'].denominator) for r in eligible),
                        ';'.join(str(r['bound'].numerator)+'/'+str(r['bound'].denominator) for r in eligible)]
                writer.write('\t'.join(fields)+'\n');count+=1
            if (index+1)%128==0:print('ORACLE fixtures:',index+1,flush=True)
    cp=[str(ROOT/'build/classes')]
    methods=['growth','nobound','window-utility']
    if a.include_author:
        cp.append(str(ROOT/'build/author_opp_classes'));methods.append('author-opp')
    command=['java','-Xmx1g','-ea','-cp',os.pathsep.join(cp),'org.uopp.test.ExactOracleBatch',str(tasks),str(out/'checks.csv'),','.join(methods)]
    with (out/'run.log').open('w',encoding='utf-8') as log:
        run=subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
    with (out/'checks.csv').open(encoding='utf-8',newline='') as handle:checks=list(csv.DictReader(handle))
    failures=[r for r in checks if r['status']!='PASS']
    unchanged=sources=={str(s.relative_to(ROOT)):hashlib.sha256(s.read_bytes()).hexdigest() for s in source_paths}
    status='PASS' if run.returncode==0 and not failures and len(checks)==count*len(methods) and unchanged else 'FAIL'
    record=dict(status=status,fixtures=len(selected),full_corpus=a.limit==2048,scenarios=count,comparisons=len(checks),failures=len(failures),
                methods=methods,arithmetic='exact-rational',domain='alpha=1,lambda=0,minStability=0,direct RUOB',
                verified=['patterns','occurrence starts','support by starts','exact score','exact direct RUOB','Top-K/order','minUtility binary64 boundary thresholds'],
                source_hashes=sources,source_unchanged_during_audit=unchanged,
                oracle_tasks_sha256=hashlib.sha256(tasks.read_bytes()).hexdigest(),python=sys.version,command=command,
                scope='Finite-domain independent exact-policy checks; no general exp/sqrt certificate, no native SOTA performance claim')
    (out/'SUMMARY.json').write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in record.items() if k not in ['source_hashes','command']},indent=2))
    if status!='PASS':raise SystemExit(2)

if __name__=='__main__':main()
