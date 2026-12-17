#!/usr/bin/env python3
"""Convert cited public multivariate time-series data to the exact UOPP value,utility CSV format.
Source columns are NEVER presented as ground-truth monetary utility; context is an EXTERNAL PROXY.
Missing policy 'linear' is retrospective interpolation, valid for descriptive mining but not causal forecasting.
"""
import argparse,csv,json,hashlib,math
from pathlib import Path

ap=argparse.ArgumentParser(description='Chuyen CSV du lieu thuc thanh value,utility va luu provenance JSON')
ap.add_argument('--input',required=True,help='CSV goc')
ap.add_argument('--output',required=True,help='CSV thu nghiem value,utility')
ap.add_argument('--dataset',choices=['beijing_pm25','beijing_temp_pm25','household_power','household_voltage_energy','jena_temperature'],required=True)
ap.add_argument('--missing',choices=['linear','drop','error','longest-run'],default='linear')
ap.add_argument('--max-rows',type=int,default=0,help='0 = toan bo; >0 = chi dung prefix (KHONG phai toan bo dataset)')
a=ap.parse_args()
source=Path(a.input);dest=Path(a.output);dest.parent.mkdir(parents=True,exist_ok=True)
if source.resolve()==dest.resolve():raise SystemExit('Raw source and transformed output must have different paths')
params={
 'beijing_pm25':('pm2.5',None,','),
 'beijing_temp_pm25':('TEMP','pm2.5',','),
 'household_power':('Global_active_power',None,';'),
 'household_voltage_energy':('Voltage','Global_active_power',';'),
 'jena_temperature':('T (degC)',None,',')
}
xcol,ucol,sep=params[a.dataset]
values=[];ext=[];count=0;missing_x=0;missing_u=0

def parse(t):
 try:
  v=float(t)
  return v if math.isfinite(v) else None
 except (ValueError,TypeError):return None

with source.open(newline='',encoding='utf-8-sig') as f:
 for row in csv.DictReader(f,delimiter=sep):
  count+=1
  if xcol not in row: raise SystemExit(f'Missing column {xcol!r}; found {list(row)}')
  if ucol and ucol not in row:raise SystemExit(f'Missing column {ucol!r}')
  x=parse(row[xcol]);u=parse(row[ucol]) if ucol else 1.0
  if a.dataset=='household_voltage_energy' and u is not None:u*=1000.0/60.0
  missing_x+=x is None;missing_u+=u is None
  values.append(x);ext.append(u)
  if a.max_rows and count>=a.max_rows:break

def interpolate(seq,kind):
 good=[i for i,v in enumerate(seq) if v is not None]
 if not good:raise SystemExit(f'All {kind} values missing')
 if a.missing=='error' and len(good)!=len(seq):raise SystemExit(f'Missing {kind}: {len(seq)-len(good)}')
 if a.missing in ['drop','longest-run']:return seq
 # fill leading/trailing by nearest observed; linear between neighbors preserving all timestamps
 arr=seq[:]
 for i in range(good[0]):arr[i]=seq[good[0]]
 for i in range(good[-1]+1,len(arr)):arr[i]=seq[good[-1]]
 for j in range(len(good)-1):
  lo,hi=good[j],good[j+1]
  for i in range(lo+1,hi):arr[i]=seq[lo]+(seq[hi]-seq[lo])*(i-lo)/(hi-lo)
 return arr
observed=[v is not None and u is not None for v,u in zip(values,ext)]
first_row=0;last_row=count
if a.missing=='longest-run':
 best_start=best_length=current_start=current_length=0
 for i,ok in enumerate(observed):
  if ok:
   if current_length==0:current_start=i
   current_length+=1
   if current_length>best_length:best_start,best_length=current_start,current_length
  else:current_length=0
 first_row,last_row=best_start,best_start+best_length
 values=values[first_row:last_row];ext=ext[first_row:last_row]
values=interpolate(values,'value');ext=interpolate(ext,'utility')
kept=[(v,u) for v,u in zip(values,ext) if v is not None and u is not None]
if len(kept)<2:raise SystemExit('Need >= 2 observations')
if any(u<0 for _,u in kept):raise SystemExit('Negative context utility: cannot use RUOB')
with dest.open('w',newline='',encoding='utf-8') as f:
 writer=csv.writer(f);writer.writerow(['value','utility']);writer.writerows((f'{x:.12g}',f'{u:.12g}') for x,u in kept)
sha=hashlib.sha256(dest.read_bytes()).hexdigest()
meta={
 'dataset':a.dataset,'source_path':str(source.resolve()),'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
 'input_rows_read':count,'output_rows':len(kept),'missing_values':missing_x,'missing_context_utility':missing_u,
 'missing_policy':a.missing,'max_rows':a.max_rows,'output_sha256':sha,
 'source_start_row_1based':first_row+1,'source_end_row_1based':last_row,
 'fully_observed_input_rows':sum(observed),'imputed_input_rows':(sum(not x for x in observed) if a.missing=='linear' else 0),
 'measurement':xcol,'utility':('Global_active_power * 1000 / 60 Wh per minute' if a.dataset=='household_voltage_energy' else ucol or 'u_i=1 constant; no domain utility'),
 'utility_interpretation':('measured energy associated with voltage patterns; NOT validated monetary loss or causal benefit' if a.dataset=='household_voltage_energy' else 'co-measured PM2.5 exposure proxy, NOT validated domain loss function' if ucol else 'frequency/forgetting baseline only'),
 'chronology':'original file order, no shuffling; value,utility output has position indices, not timestamps; raw file retains timestamps',
 'caveat':'drop compresses calendar gaps; linear interpolation uses future observations and must not be used as a causal forecasting procedure'
}
dest.with_suffix('.provenance.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
print(f"DATASET PREPARED: {dest}, n={len(kept)}, missing_X={missing_x}, missing_U={missing_u}, sha256={sha}")
