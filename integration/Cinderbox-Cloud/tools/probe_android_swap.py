"""Probe Android directory swaps in fresh dedicated directories, preserving evidence.

No game, application, account or actual save directory is read or changed. A completed
probe marker and the app_process exit code are reported independently because some
emulators crash during app_process shutdown after all Java code has completed.
"""
from __future__ import annotations
import argparse, datetime, hashlib, json, subprocess, uuid, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT.parent / '.tools'
JDK = TOOLS / 'jdk-17.0.21.1+2/bin'
SDK = TOOLS / 'android-sdk'
ADB = SDK / 'platform-tools/adb.exe'

def invoke(parts, *, check=True):
    result = subprocess.run([str(p) for p in parts], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding='utf-8', errors='replace')
    if check and result.returncode:
        raise RuntimeError(f'Command failed ({result.returncode}): {parts!r}\n{result.stdout}')
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial', default='127.0.0.1:16384')
    parser.add_argument('--scope', choices=['both','all','external','private','emulated','canonical-download'], default='both')
    args=parser.parse_args()
    run_id=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:10]
    work=ROOT/'build/android-swap-probe'/run_id
    evidence=ROOT/'evidence/android-swap-probe'/run_id
    classes=work/'classes';dex=work/'dex'
    classes.mkdir(parents=True);dex.mkdir();evidence.mkdir(parents=True)
    android=SDK/'platforms/android-35/android.jar'
    invoke([JDK/'javac.exe','-source','8','-target','8','-bootclasspath',android,'-d',classes,ROOT/'tools/AndroidSwapProbe.java'])
    jar=work/'probe.jar'
    with zipfile.ZipFile(jar,'w',zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(classes.rglob('*.class')): archive.write(file,file.relative_to(classes).as_posix())
    invoke([JDK/'java.exe','-cp',SDK/'build-tools/35.0.0/lib/d8.jar','com.android.tools.r8.D8','--min-api','26','--lib',android,'--output',dex,jar])
    def adb(*parts, check=True): return invoke([ADB,'-s',args.serial,*parts],check=check)
    target='/data/local/tmp/cinderbox-cloud-swap-probe-'+run_id+'.dex'
    adb('push',dex/'classes.dex',target);adb('shell','chmod','444',target)
    props={name:adb('shell','getprop',name).stdout.strip() for name in ['ro.product.model','ro.product.manufacturer','ro.build.version.sdk','ro.build.fingerprint','ro.product.cpu.abi']}
    report={'run_id':run_id,'serial':args.serial,'device':props,'real_game_saves':False,'source_sha256':{name:hashlib.sha256((ROOT/'tools'/name).read_bytes()).hexdigest() for name in ['AndroidSwapProbe.java','probe_android_swap.py']},'dex_sha256':hashlib.sha256((dex/'classes.dex').read_bytes()).hexdigest(),'roots':{}}
    scopes={'both':['external','private'],'all':['external','emulated','canonical-download','private']}.get(args.scope,[args.scope])
    (evidence/'filesystems.txt').write_text(adb('shell','stat','-f','/sdcard/Download','/sdcard','/data/local/tmp').stdout,encoding='utf-8')
    for scope in scopes:
        parent={'external':'/sdcard/Download','private':'/data/local/tmp','emulated':'/sdcard','canonical-download':'/storage/emulated/0/Download'}[scope]
        # The Download alias resolves to the same directory as canonical-download.
        # Separate scope suffixes preserve the mandatory fresh-root guarantee.
        remote=parent+'/CinderboxCloudSwapProbe/'+run_id+'-'+scope
        result=adb('shell','env','CLASSPATH='+target,'app_process','/system/bin','com.sync.cinderbox.cloud.probe.AndroidSwapProbe',remote,check=False)
        (evidence/(scope+'.log')).write_text(result.stdout,encoding='utf-8')
        events=[]
        for line in result.stdout.splitlines():
            try:
                row=json.loads(line)
                if isinstance(row,dict) and 'phase' in row: events.append(row)
            except json.JSONDecodeError: pass
        (evidence/(scope+'.json')).write_text(json.dumps(events,ensure_ascii=False,indent=2),encoding='utf-8')
        completed=any(row['phase']=='complete' and row.get('cases')==11 for row in events)
        case_errors=[{'case':row['case'],'error':row['error']} for row in events if row['phase']=='case-error']
        summary={}; publication_checks=0; publication_failures=[]
        for row in events:
            if row['phase'] in ['immediate-live','50ms-live','500ms-live','2000ms-live','after-delete-live']:
                summary.setdefault(row['case'],{})[row['phase']]={f['name']:f.get('javaRead',f.get('javaError')) for f in row['files']}
                publication_checks+=1
                if not row['exists']: publication_failures.append({'case':row['case'],'phase':row['phase'],'reason':'published root missing'})
                for file in row['files']:
                    absent=row['case']=='atomic-empty' or (row['case']=='atomic-flat' and '/' in file['name'])
                    for method in ['javaRead','nioRead','dotRead','osRead']:
                        publication_checks+=1
                        correct=(not file['exists'] and method not in file) if absent else file.get(method)=='new:'+file['name']
                        if not correct: publication_failures.append({'case':row['case'],'phase':row['phase'],'file':file['name'],'method':method,'actual':file.get(method,file.get(method.replace('Read','Error')))})
        pull=adb('pull',remote,evidence/('device-'+scope),check=False)
        report['roots'][scope]={'path':remote,'completed':completed,'all_cases_pass':completed and not case_errors and not publication_failures,'case_errors':case_errors,'publication_checks':publication_checks,'publication_failures':publication_failures,'app_process_exit':result.returncode,'exit_clean':result.returncode==0,'events':len(events),'pull_exit':pull.returncode,'summary':summary}
        (evidence/(scope+'-pull.txt')).write_text(pull.stdout,encoding='utf-8')
    (evidence/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'evidence':str(evidence),'run_id':run_id,'roots':{scope:{k:v for k,v in result.items() if k!='summary'} for scope,result in report['roots'].items()}},ensure_ascii=False,indent=2))
    if not all(item['completed'] for item in report['roots'].values()): raise SystemExit(1)

if __name__=='__main__': main()
