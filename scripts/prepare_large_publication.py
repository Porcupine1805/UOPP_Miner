"""Prepare three independent real sources with explicit utility and chronology provenance."""
import argparse,array,csv,json,math,subprocess,sys
from datetime import datetime
from pathlib import Path
from publication_benchmark import sha256,write_json
ROOT=Path(__file__).resolve().parents[1]

def same_existing(dest,source,policy):
    meta=dest.with_suffix('.provenance.json')
    if not dest.exists() and not meta.exists():return False
    if dest.exists() and meta.exists():
        p=json.loads(meta.read_text(encoding='utf-8'))
        if p.get('source_sha256')==sha256(source) and p.get('output_sha256')==sha256(dest) and p.get('missing_policy')==policy:
            return True
    raise RuntimeError('Existing/incomplete prepared data preserved: '+str(dest))

def prepare_uci(kind,source,out,policy):
    name={'household_voltage_energy':'household_voltage_energy','beijing_temp_pm25':'beijing_temperature_exposure'}[kind]
    if policy=='longest-run':name+='_observed'
    dest=out/(name+'.csv')
    if not same_existing(dest,source,policy):
        subprocess.run([sys.executable,'-X','utf8',str(ROOT/'scripts/prepare_real_data.py'),
                        '--dataset',kind,'--input',str(source),'--output',str(dest),'--missing',policy],cwd=ROOT,check=True)
        p=json.loads(dest.with_suffix('.provenance.json').read_text(encoding='utf-8'))
        if kind=='beijing_temp_pm25':
            p.update(source_group='UCI Beijing PM2.5',source_url='https://doi.org/10.24432/C5JS49',
                     license='CC BY 4.0',interval_seconds=3600,
                     utility_interpretation='Hourly-aligned PM2.5 exposure proxy from US Embassy and TEMP from airport; different measurement sites; not validated loss or causality.')
        else:
            p.update(source_group='UCI Household',source_url='https://doi.org/10.24432/C58K54',
                     license='CC BY 4.0',interval_seconds=60,
                     utility_interpretation='Measured mean active power kW *1000/60 -> Wh per one-minute interval, associated with voltage patterns; not monetary loss/causal benefit.')
        write_json(dest.with_suffix('.provenance.json'),p)
    return dest

def prepare_jena(source,out):
    dest=out/'jena_temperature_humidity_observed.csv'
    policy='longest-regular-observed-run'
    if same_existing(dest,source,policy):return dest
    x=array.array('d');u=array.array('d');first=last=None;previous=None
    backward=duplicate=gaps=invalid=0;examples=[]
    best_start=best_length=run_start=run_length=0;start_time=best_start_time=best_end_time=None
    with source.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        for i,row in enumerate(reader):
            time=datetime.strptime(row['Date Time'],'%d.%m.%Y %H:%M:%S')
            value=float(row['T (degC)']);utility=float(row['rh (%)'])
            valid=math.isfinite(value) and math.isfinite(utility) and value!=-9999 and 0<=utility<=100
            x.append(value);u.append(utility);first=first or time;last=time
            delta=(time-previous).total_seconds() if previous is not None else None
            if delta is not None:
                backward+=delta<0;duplicate+=delta==0;gaps+=delta>600
                if delta!=600 and len(examples)<20:examples.append(dict(source_row_1based=i+1,timestamp=str(time),delta_seconds=delta))
            if valid:
                if run_length==0 or delta!=600:run_start=i;run_length=1;start_time=time
                else:run_length+=1
                if run_length>best_length:
                    best_start,best_length=run_start,run_length;best_start_time=start_time;best_end_time=time
            else:invalid+=1;run_length=0
            previous=time
    if best_length<2:raise RuntimeError('No usable regular observed segment')
    with dest.open('x',encoding='utf-8',newline='') as f:
        w=csv.writer(f);w.writerow(['value','utility'])
        w.writerows((x[i],u[i]) for i in range(best_start,best_start+best_length))
    write_json(dest.with_suffix('.provenance.json'),dict(dataset=dest.stem,source_group='MPI-BGC Jena',
        source_path=str(source.resolve()),source_url='https://www.tensorflow.org/tutorials/structured_data/time_series',
        original_source_url='https://www.bgc-jena.mpg.de/wetter/',source_sha256=sha256(source),output_sha256=sha256(dest),
        input_rows_read=len(x),output_rows=best_length,source_start_row_1based=best_start+1,source_end_row_1based=best_start+best_length,
        raw_first_timestamp=str(first),raw_last_timestamp=str(last),first_timestamp=str(best_start_time),last_timestamp=str(best_end_time),
        interval_seconds=600,backward_timestamp_steps=backward,duplicate_adjacent_timestamps=duplicate,large_timestamp_gaps=gaps,
        irregular_time_examples=examples,missing_values=invalid,missing_context_utility=0,imputed_input_rows=0,missing_policy=policy,
        measurement='T (degC)',utility='rh (%)',utility_interpretation='Measured relative-humidity context proxy, not validated utility/loss or causal benefit.',
        chronology='Longest uninterrupted 600-second segment with finite selected measurements; original row order retained; no sort/deduplication/concatenation/interpolation.',
        license='No redistribution license inferred from tutorial code license; retain source attribution and verify terms before sharing raw data.'))
    print('JENA OBSERVED:',len(x),'raw ->',best_length,'used;',backward,'backward steps;',gaps,'gaps')
    return dest

def prefixes(source,out):
    parent=json.loads(source.with_suffix('.provenance.json').read_text(encoding='utf-8'))
    counts={};mx=mu=union=0
    def missing(text):
        try:return not math.isfinite(float(text))
        except (ValueError,TypeError):return True
    with Path(parent['source_path']).open(encoding='utf-8-sig',newline='') as raw:
        for i,row in enumerate(csv.DictReader(raw,delimiter=';'),1):
            bx=missing(row['Voltage']);bu=missing(row['Global_active_power'])
            mx+=bx;mu+=bu;union+=bx or bu
            if i in [10000,100000,500000,1000000]:counts[i]=(mx,mu,union)
            if i>=1000000:break
    for n in [10000,100000,500000,1000000]:
        dest=out/f'household_voltage_energy_prefix_{n}.csv'
        if not same_existing(dest,source,'chronological-prefix'):
            with source.open(newline='',encoding='utf-8') as f,dest.open('x',newline='',encoding='utf-8') as g:
                reader=csv.DictReader(f);w=csv.writer(g);w.writerow(['value','utility'])
                for i,row in enumerate(reader):
                    if i==n:break
                    w.writerow([row['value'],row['utility']])
        write_json(dest.with_suffix('.provenance.json'),dict(dataset=dest.stem,source_group='UCI Household',source_path=str(source),
            source_sha256=sha256(source),output_sha256=sha256(dest),output_rows=n,missing_policy='chronological-prefix',
            missing_X_raw_prefix=counts[n][0],missing_U_raw_prefix=counts[n][1],imputed_input_rows=counts[n][2],
            parent_provenance=parent,scope='Nested chronological prefix, not an independent dataset; inherits full-series retrospective preparation.'))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--raw-dir',type=Path,default=ROOT/'data/raw')
    p.add_argument('--jena-raw-dir',type=Path);p.add_argument('--outdir',default='data/large_publication');a=p.parse_args()
    out=ROOT/a.outdir;out.mkdir(parents=True,exist_ok=True);raw=a.raw_dir
    jena=(a.jena_raw_dir or raw)/'jena_climate_2009_2016.csv'
    files=[prepare_uci('beijing_temp_pm25',raw/'beijing_pm25.csv',out,'linear'),
           prepare_uci('household_voltage_energy',raw/'household_power_consumption.txt',out,'linear'),
           prepare_jena(jena,out),
           prepare_uci('beijing_temp_pm25',raw/'beijing_pm25.csv',out,'longest-run'),
           prepare_uci('household_voltage_energy',raw/'household_power_consumption.txt',out,'longest-run')]
    prefixes(files[1],out)
    write_json(out/'manifest.json',[dict(path=str(p),sha256=sha256(p),provenance=json.loads(p.with_suffix('.provenance.json').read_text(encoding='utf-8'))) for p in files])
    print('Prepared three independent sources, two observed robustness variants and four nested prefixes:',out)
if __name__=='__main__':main()
