"""Build a separate, same-signed prepare-only Android instrumentation APK.

Default: local test-APK build only. --run-device installs this separate test
package and executes it against the already installed Cinderbox Cloud APK.
Only CloudService.prepareAuthentication is called. No login/QR/Guard/logout,
sync, import, restore or save IPC is sent. No target package data is cleared or
directly read. Android instrumentation can restart target processes; normal
saved-session automatic restoration may occur, and is NOT manual login proof.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
ROOT=next(p for p in Path(__file__).resolve().parents if (p/'cloud-android/src').is_dir())
TARGET='com.sync.cinderbox'
TEST_PACKAGE='com.sync.cinderbox.authprepare.review'
RUNNER=TEST_PACKAGE+'.PrepareInstrumentation'
TOOLS=ROOT.parent/'.tools'
JDK=TOOLS/'jdk-17.0.21.1+2/bin'
BT=TOOLS/'android-sdk/build-tools/35.0.0'
ANDROID=TOOLS/'android-sdk/platforms/android-35/android.jar'
ADB=TOOLS/'android-sdk/platform-tools/adb.exe'
BASE=ROOT/'build/review-harnesses/auth-prepare-device'

JAVA=r'''package com.sync.cinderbox.authprepare.review;
import android.app.*;import android.content.*;import android.os.*;import java.lang.reflect.*;
@SuppressWarnings("deprecation") public final class PrepareInstrumentation extends Instrumentation {
 private final Bundle result=new Bundle();private long preparedAt;
 @Override public void onCreate(Bundle args){super.onCreate(args);start();}
 private void phase(String name){Bundle b=new Bundle(result);b.putString("phase",name);sendStatus(1,b);}
 private void observe(String prefix){
  ActivityManager manager=(ActivityManager)getTargetContext().getSystemService(Context.ACTIVITY_SERVICE);
  boolean present=false,foreground=false,started=false;
  for(ActivityManager.RunningServiceInfo service:manager.getRunningServices(100)){
   if("com.sync.cinderbox.cloud.CloudService".equals(service.service.getClassName())){present=true;foreground=service.foreground;started=service.started;}
  }
  result.putBoolean(prefix+"ServicePresent",present);result.putBoolean(prefix+"Foreground",foreground);result.putBoolean(prefix+"Started",started);
 }
 @Override public void onStart(){
  try{
   Intent launch=getTargetContext().getPackageManager().getLaunchIntentForPackage("com.sync.cinderbox");
   if(launch==null)throw new IllegalStateException("Target launcher not found");
   Activity activity=startActivitySync(launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));waitForIdleSync();
   if(activity==null)throw new IllegalStateException("Visible target activity not available");
   final Throwable[] failure=new Throwable[1];final long[] token=new long[1];
   runOnMainSync(()->{try{
    Class<?> service=Class.forName("com.sync.cinderbox.cloud.CloudService",true,getTargetContext().getClassLoader());
    token[0]=((Long)service.getMethod("prepareAuthentication",Context.class).invoke(null,activity)).longValue();
   }catch(Throwable e){failure[0]=e;}});
   if(failure[0]!=null)throw new IllegalStateException("Preparation invocation failed",failure[0]);
   preparedAt=SystemClock.elapsedRealtime();result.putBoolean("prepareCalledOnce",true);result.putBoolean("positiveToken",token[0]>0);
   result.putBoolean("sentAuthenticationIpc",false);result.putBoolean("sentCloudOrSaveIpc",false);
   long readyDeadline=SystemClock.elapsedRealtime()+4000;
   do{SystemClock.sleep(100);observe("prepared");}while(!result.getBoolean("preparedForeground")&&SystemClock.elapsedRealtime()<readyDeadline);
   phase("ACTIVE");
   // Python backgrounds the launcher after observing ACTIVE. No further app IPC.
   SystemClock.sleep(10_600);observe("expired");result.putLong("observedElapsedMs",SystemClock.elapsedRealtime()-preparedAt);
   boolean ok=token[0]>0&&result.getBoolean("preparedForeground")&&result.getBoolean("preparedStarted")&&!result.getBoolean("expiredForeground")&&!result.getBoolean("expiredStarted");
   result.putBoolean("ok",ok);phase("EXPIRED");finish(ok?Activity.RESULT_OK:Activity.RESULT_CANCELED,result);
  }catch(Throwable e){result.putBoolean("ok",false);result.putString("errorClass",e.getClass().getSimpleName());Throwable cause=e.getCause();result.putString("causeClass",cause==null?"":cause.getClass().getSimpleName());phase("FAILED");finish(Activity.RESULT_CANCELED,result);}
 }
}
'''

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def held_auth_wakelocks(power):
    # dumpsys also retains ACQ/REL history. Only current lock rows prove a hold.
    return [line for line in power.splitlines() if line.strip().startswith('PARTIAL_WAKE_LOCK ') and "'"+TARGET+":steam-auth'" in line]
def run(command,*,timeout=90,required=True):
    p=subprocess.run(list(map(str,command)),capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout)
    if required and p.returncode:raise RuntimeError(f'Command failed ({p.returncode}): {command[0]}\n'+p.stdout+p.stderr)
    return p

def build():
    required=[JDK/'javac.exe',JDK/'java.exe',BT/'aapt.exe',BT/'zipalign.exe',BT/'lib/d8.jar',BT/'lib/apksigner.jar',ANDROID]
    key=ROOT/'signing/cinderbox-cloud-local.p12';password=ROOT/'signing/cinderbox-cloud-local.password'
    # Never generate/rotate signing material as a test side effect.
    required += [key,password]
    missing=[str(p) for p in required if not p.is_file()]
    if missing:raise RuntimeError('Required existing build input missing: '+', '.join(missing))
    BASE.mkdir(parents=True,exist_ok=True)
    manifest=BASE/'AndroidManifest.xml';source=BASE/'src/com/sync/cinderbox/authprepare/review/PrepareInstrumentation.java';source.parent.mkdir(parents=True,exist_ok=True)
    manifest.write_text(f'''<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="{TEST_PACKAGE}" android:versionCode="1" android:versionName="prepare-only-1"><uses-sdk android:minSdkVersion="26" android:targetSdkVersion="35"/><application android:label="Cinderbox Auth Prepare Review" android:hasCode="true" android:testOnly="true"/><instrumentation android:name="{RUNNER}" android:targetPackage="{TARGET}" android:functionalTest="true" android:handleProfiling="false"/></manifest>''',encoding='utf-8')
    source.write_text(JAVA,encoding='utf-8');classes=BASE/'classes';classes.mkdir(exist_ok=True);dex=BASE/'dex';dex.mkdir(exist_ok=True)
    run([JDK/'javac.exe','-J-Duser.language=en','-J-Dfile.encoding=UTF-8','--release','11','-encoding','UTF-8','-cp',ANDROID,'-d',classes,source])
    jar=BASE/'instrumentation.jar'
    with zipfile.ZipFile(jar,'w',zipfile.ZIP_DEFLATED) as archive:
        for p in sorted(classes.rglob('*.class')):archive.write(p,p.relative_to(classes).as_posix())
    run([JDK/'java.exe','-cp',BT/'lib/d8.jar','com.android.tools.r8.D8','--min-api','26','--lib',ANDROID,'--output',dex,jar])
    base=BASE/'manifest.apk';unsigned=BASE/'unsigned.apk';aligned=BASE/'aligned.apk';signed=BASE/'auth-prepare-review.apk'
    run([BT/'aapt.exe','package','-f','-M',manifest,'-I',ANDROID,'-F',base])
    with zipfile.ZipFile(base) as original,zipfile.ZipFile(unsigned,'w') as archive:
        for info in original.infolist():archive.writestr(info,original.read(info))
        archive.write(dex/'classes.dex','classes.dex')
    run([BT/'zipalign.exe','-f','4',unsigned,aligned])
    run([JDK/'java.exe','-jar',BT/'lib/apksigner.jar','sign','--ks',key,'--ks-key-alias','cinderbox-cloud','--ks-pass','file:'+str(password),'--out',signed,aligned])
    verify=run([JDK/'java.exe','-jar',BT/'lib/apksigner.jar','verify','--verbose','--print-certs',signed])
    (BASE/'signature.txt').write_text(verify.stdout+verify.stderr,encoding='utf-8')
    report={'ok':True,'scope':'build separate test-only instrumentation APK; no target APK build or device use','apk':str(signed),'sha256':sha(signed),'bytes':signed.stat().st_size,'signature_verified':True,'target_package':TARGET,'test_package':TEST_PACKAGE,'source_sha256':sha(source),'runner_sha256':sha(__file__),'built_against_android35':True,'real_account_used':False,'manual_authentication_executed':False,'cloud_operations_dispatched':False,'save_storage_accessed':False}
    (BASE/'build-result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return signed,report

def device(signed,serial,output):
    output.mkdir(parents=True,exist_ok=True)
    def adb(*args,required=True,timeout=30):return run([ADB,'-s',serial,*args],required=required,timeout=timeout)
    report={'ok':False,'serial':serial,'test_apk_sha256':sha(signed),'target_package':TARGET,'target_process_may_restart':True,'target_data_cleared':False,'direct_target_private_storage_access':False,'save_storage_accessed':False,'manual_authentication_executed':False,'cloud_operations_dispatched':False,'automatic_saved_session_restore_may_occur':True,'manual_or_real_login_acceptance_verified':False,'scope':'Only prepare once from visible target Activity, then HOME, observe real foreground service/wakelock and bounded 10-second preparation expiry. Normal saved-session auto-restore is not manual authentication acceptance.'}
    installed=False;process=None;transcript=[]
    try:
        report['target_package_path_present']=bool(adb('shell','pm','path',TARGET).stdout.strip())
        if not report['target_package_path_present']:raise RuntimeError('Target package is not installed; this runner never installs/replaces the target APK')
        target_paths=adb('shell','pm','path',TARGET).stdout.splitlines()
        base_path=next((line.removeprefix('package:').strip() for line in target_paths if line.strip().endswith('/base.apk')),None)
        if not base_path:raise RuntimeError('Cannot identify installed target base APK')
        target_digest=adb('shell','sha256sum',base_path).stdout.split()[0]
        expected=sha(ROOT/'dist/Cinderbox-Cloud-0.8.1-cloud-test.apk')
        if not re.fullmatch(r'[0-9a-f]{64}',target_digest) or target_digest!=expected:raise RuntimeError('Installed target APK differs from current delivery')
        report['target_apk_sha256']=target_digest
        version=adb('shell','dumpsys','package',TARGET).stdout
        report['target_version_lines']=[line.strip() for line in version.splitlines() if re.search(r'\b(versionCode|versionName|targetSdk)=',line)]
        report['test_install']=adb('install','-r','-t',str(signed),timeout=60).stdout.strip();installed=True
        command=[str(ADB),'-s',serial,'shell','am','instrument','-w','-r',TEST_PACKAGE+'/'+RUNNER]
        process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',bufsize=1)
        ready=threading.Event();finished=threading.Event()
        def reader():
            assert process.stdout is not None
            for line in process.stdout:
                transcript.append(line)
                if re.search(r'^INSTRUMENTATION_STATUS: phase=ACTIVE\s*$',line):ready.set()
            finished.set()
        thread=threading.Thread(target=reader,daemon=True);thread.start()
        deadline=time.monotonic()+40
        while not ready.wait(.2):
            if finished.is_set():raise RuntimeError('Instrumentation ended before foreground preparation')
            if time.monotonic()>deadline:raise RuntimeError('Timed out waiting for preparation-only instrumentation')
        before=adb('shell','dumpsys','activity','services',TARGET).stdout
        report['active_foreground_observed']=bool(re.search(r'isForeground=true\b',before) and 'CloudService' in before)
        report['active_started_observed']=bool(re.search(r'startRequested=true\b',before))
        report['home_key_sent']=adb('shell','input','keyevent','3').returncode==0
        # No arbitrary wait: collect actual Android state while its prep timer runs.
        background=adb('shell','dumpsys','activity','services',TARGET).stdout
        power=adb('shell','dumpsys','power').stdout
        report['background_foreground_observed']=bool(re.search(r'isForeground=true\b',background) and 'CloudService' in background)
        report['background_wakelock_observed']=bool(held_auth_wakelocks(power))
        (output/'service-active.txt').write_text(before,encoding='utf-8');(output/'service-background.txt').write_text(background,encoding='utf-8')
        # Store only this test's wakelock lines, not unrelated device information.
        (output/'auth-wakelock.txt').write_text('\n'.join(held_auth_wakelocks(power))+'\n',encoding='utf-8')
        process.wait(timeout=30);thread.join(timeout=2)
        text=''.join(transcript);(output/'instrumentation.txt').write_text(text,encoding='utf-8')
        result={}
        for line in text.splitlines():
            match=re.match(r'INSTRUMENTATION_RESULT: ([^=]+)=(.*)',line)
            if match:result[match[1]]=match[2]
        report['instrumentation_result']=result;report['instrumentation_exit']=process.returncode
        after=adb('shell','dumpsys','activity','services',TARGET).stdout
        end_power=adb('shell','dumpsys','power').stdout
        report['foreground_removed_after_prep']=not bool(re.search(r'isForeground=true\b',after) and 'CloudService' in after)
        report['wakelock_released_after_prep']=not held_auth_wakelocks(end_power)
        (output/'auth-wakelock-after.txt').write_text('\n'.join(held_auth_wakelocks(end_power))+'\n',encoding='utf-8')
        (output/'service-after.txt').write_text(after,encoding='utf-8')
        report['ok']=all(report.get(k) for k in ('active_foreground_observed','active_started_observed','home_key_sent','background_foreground_observed','background_wakelock_observed','foreground_removed_after_prep','wakelock_released_after_prep')) and result.get('ok')=='true' and result.get('sentAuthenticationIpc')=='false' and result.get('sentCloudOrSaveIpc')=='false' and process.returncode==0
    except Exception as e:report['error']=type(e).__name__+': '+str(e)
    finally:
        if process is not None and process.poll() is None:
            # End only this host-side adb wait; do not force-stop/clear the user's app.
            process.terminate()
            try:process.wait(timeout=3)
            except subprocess.TimeoutExpired:process.kill()
        if transcript:(output/'instrumentation.txt').write_text(''.join(transcript),encoding='utf-8')
        if installed:report['test_uninstall']=adb('uninstall',TEST_PACKAGE,required=False).stdout.strip()
        (output/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run-device',action='store_true');p.add_argument('--serial',default='127.0.0.1:16384');p.add_argument('--output',type=Path,default=ROOT/'evidence/cloud6-auth-prepare-device');a=p.parse_args()
    apk,report=build()
    if a.run_device:report=device(apk,a.serial,a.output)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['ok'] else 1

if __name__=='__main__':raise SystemExit(main())
