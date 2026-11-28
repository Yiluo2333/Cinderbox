"""Run the fake-remote core checks on Android's actual SAX and external filesystem.

Uses only a fresh temporary directory beneath /sdcard/CinderboxCloudCoreTests;
does not read the application's files, accounts, or actual game farms.
"""
from __future__ import annotations
import argparse, json, subprocess, zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
TOOLS=ROOT.parent/'.tools'
JDK=TOOLS/'jdk-17.0.21.1+2/bin'
ADB=TOOLS/'android-sdk/platform-tools/adb.exe'

def run(args):
    result=subprocess.run([str(a) for a in args],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace')
    if result.returncode:raise RuntimeError(result.stdout)
    return result.stdout

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--serial',default='127.0.0.1:16384');parser.add_argument('--private-tmp',action='store_true');args=parser.parse_args()
    work=ROOT/'build/android-core-tests';work.mkdir(parents=True,exist_ok=True)
    run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',ROOT/'cloud-core/build.ps1'])
    jar=work/'tests.jar'
    with zipfile.ZipFile(jar,'w',zipfile.ZIP_DEFLATED) as archive:
        for folder in ['main-classes','test-classes']:
            base=ROOT/'cloud-core/build'/folder
            for file in sorted(base.rglob('*.class')):archive.write(file,file.relative_to(base).as_posix())
    dex=work/'dex';dex.mkdir(exist_ok=True)
    run([JDK/'java.exe','-cp',TOOLS/'android-sdk/build-tools/35.0.0/lib/d8.jar','com.android.tools.r8.D8','--min-api','26','--lib',TOOLS/'android-sdk/platforms/android-35/android.jar','--output',dex,jar])
    if len(list(dex.glob('classes*.dex')))!=1:raise RuntimeError('Expected one isolated test DEX')
    def adb(*parts):return run([ADB,'-s',args.serial,*parts])
    target='/data/local/tmp/cinderbox-cloud-core-tests.dex'
    # A fresh phone has no prior test DEX. Create only our dedicated target
    # before making an existing read-only copy writable for replacement.
    adb('shell','touch',target);adb('shell','chmod','644',target);adb('push',dex/'classes.dex',target);adb('shell','chmod','444',target)
    tmp='/data/local/tmp/CinderboxCloudCoreTests' if args.private_tmp else '/sdcard/CinderboxCloudCoreTests'
    adb('shell','mkdir','-p',tmp)
    result=subprocess.run([str(ADB),'-s',args.serial,'shell','env','CLASSPATH='+target,'app_process','-Djava.io.tmpdir='+tmp,'/system/bin','com.sync.cinderbox.cloud.core.CloudSyncCoreTest'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace')
    output=result.stdout
    completed=all(marker in output for marker in ['PASS SaveValidator:','directory-swap assertions','assertions; fake remote only; all test roots temporary'])
    evidence=ROOT/'evidence';stem='core-tests-android-'+('private' if args.private_tmp else 'external')
    (evidence/(stem+'.txt')).write_text(output,encoding='utf-8')
    if not completed:
        (evidence/(stem+'-errors.txt')).write_text(adb('logcat','-d','-t','180','-s','AndroidRuntime:E'),encoding='utf-8')
    report={'ok':completed and result.returncode==0,'assertions_completed':completed,'process_exit_clean':result.returncode==0,'exit_code':result.returncode,'serial':args.serial,'api':adb('shell','getprop','ro.build.version.sdk').strip(),'filesystem':tmp+'; fresh temporary children only','real_steam':False,'real_game_saves':False,'output':output}
    (evidence/(stem+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if not completed:raise RuntimeError('Android core assertions did not complete; see evidence/'+stem+'-errors.txt')
    if result.returncode:raise RuntimeError('Android core assertions completed, but process exit was not clean ('+str(result.returncode)+'); see evidence/'+stem+'.json')

if __name__=='__main__':main()
