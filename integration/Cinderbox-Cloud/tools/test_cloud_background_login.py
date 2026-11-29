"""Execute production background help and exact Fragment actions with JVM doubles."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import unittest
import test_cloud_theme as theme

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'cloud-android/src/com/sync/cinderbox/cloud'
BUILD = ROOT / 'build/background-login-ui-validation'
METHODS = ('showBackgroundLoginHelp', 'copyLoginDiagnostics', 'restoreLoginDisplay')
STUBS = {
 'android/os/Build.java': '''package android.os;public final class Build {public static String MANUFACTURER="Xiaomi",MODEL="Redmi K70";public static class VERSION {public static int SDK_INT=35;public static String RELEASE="15";}}''',
 'android/os/PowerManager.java': '''package android.os;public class PowerManager {public boolean ignoring,fail;public boolean isIgnoringBatteryOptimizations(String p){if(fail)throw new SecurityException();if(!p.equals("com.sync.cinderbox"))throw new AssertionError();return ignoring;}}''',
 'android/net/Uri.java': '''package android.net;public final class Uri {public final String value;private Uri(String v){value=v;}public static Uri parse(String v){return new Uri(v);}}''',
 'android/provider/Settings.java': '''package android.provider;public final class Settings {public static final String ACTION_APPLICATION_DETAILS_SETTINGS="android.settings.APPLICATION_DETAILS_SETTINGS";}''',
 'android/content/Intent.java': '''package android.content;import android.net.Uri;public class Intent {public static final int FLAG_ACTIVITY_NEW_TASK=0x10000000;public final String action;public final Uri data;public int flags;public Intent(String a,Uri d){action=a;data=d;}public Intent addFlags(int f){flags|=f;return this;}}''',
 'android/content/ClipData.java': '''package android.content;public final class ClipData {public final String label,text;private ClipData(CharSequence l,CharSequence t){label=l.toString();text=t.toString();}public static ClipData newPlainText(CharSequence l,CharSequence t){return new ClipData(l,t);}}''',
 'android/content/ClipboardManager.java': '''package android.content;public class ClipboardManager {public ClipData clip;public boolean fail;public int writes;public void setPrimaryClip(ClipData c){if(fail)throw new SecurityException();clip=c;writes++;}}''',
 'android/content/pm/PackageInfo.java': '''package android.content.pm;public class PackageInfo {public String versionName="0.8.1-cloud.8";}''',
 'android/content/pm/PackageManager.java': '''package android.content.pm;public class PackageManager {public boolean fail;public PackageInfo getPackageInfo(String p,int f)throws Exception{if(fail)throw new Exception();if(!p.equals("com.sync.cinderbox")||f!=0)throw new AssertionError();return new PackageInfo();}}''',
 'android/content/Context.java': '''package android.content;import android.os.PowerManager;import android.content.pm.PackageManager;import java.util.*;public class Context {public static final String POWER_SERVICE="power",CLIPBOARD_SERVICE="clipboard";public PowerManager power=new PowerManager();public ClipboardManager clipboard=new ClipboardManager();public PackageManager packages=new PackageManager();public boolean failLaunch,failServices;public final List<Intent> opened=new ArrayList<>();public Object getSystemService(String key){if(failServices)throw new SecurityException();if(key.equals(POWER_SERVICE))return power;if(key.equals(CLIPBOARD_SERVICE))return clipboard;throw new AssertionError();}public String getPackageName(){return "com.sync.cinderbox";}public PackageManager getPackageManager(){return packages;}public void startActivity(Intent i){if(failLaunch)throw new SecurityException();opened.add(i);}}''',
 'android/content/DialogInterface.java': '''package android.content;public interface DialogInterface {interface OnClickListener {void onClick(DialogInterface d,int w);}}''',
 'android/app/AlertDialog.java': '''package android.app;import android.content.*;public class AlertDialog implements DialogInterface {public String title,message;public DialogInterface.OnClickListener positive,neutral;public static class Builder {private final AlertDialog d=new AlertDialog();public Builder(Context c){}public Builder setTitle(String s){d.title=s;return this;}public Builder setMessage(String s){d.message=s;return this;}public Builder setNegativeButton(String s,DialogInterface.OnClickListener l){return this;}public Builder setPositiveButton(String s,DialogInterface.OnClickListener l){d.positive=l;return this;}public Builder setNeutralButton(String s,DialogInterface.OnClickListener l){d.neutral=l;return this;}public AlertDialog create(){return d;}}}''',
}

HARNESS = r'''package com.sync.cinderbox.cloud;
import android.app.*;import android.content.*;import android.os.Build;
public class BackgroundLoginUiTest {
 static int checks;static void v(boolean b,String s){checks++;if(!b)throw new AssertionError(s);}
 static final String LOGIN="login",LOGIN_QR="qr";String screen=LOGIN,loginMethod=LOGIN_QR,loginDiagnostics="",toast="";boolean started=true,added=true,qrWanted;Context context=new Context();AlertDialog dialog;int shown;
 Context getContext(){return context;}Context requireContext(){if(context==null)throw new IllegalStateException();return context;}boolean isAdded(){return added;}void toast(String s){toast=s;}void showDialog(AlertDialog d,boolean destructive){v(!destructive,"help not destructive");dialog=d;shown++;}
__METHODS__
 public static void main(String[] args){
  for(String maker:new String[]{"Xiaomi","REDMI","POCO"}){Build.MANUFACTURER=maker;String a=CloudBackgroundLogin.advice();v(a.contains("无限制")&&a.contains("名称可能不同"),"vendor guide qualified");v(a.contains("通知已开启")&&a.contains("返回本应用"),"notification/power distinction");}
  Build.MANUFACTURER="Google";v(!CloudBackgroundLogin.advice().contains("小米／Redmi"),"generic guide");Build.MANUFACTURER=null;v(CloudBackgroundLogin.advice().contains("后台运行"),"missing maker safe");Build.MANUFACTURER="Xiaomi";v(CloudBackgroundLogin.advice().contains("无需反复修改同一设置"),"already unrestricted does not repeat settings loop");
  Context c=new Context();String report=CloudBackgroundLogin.deviceReport(c);v(report.contains("0.8.1-cloud.8")&&report.contains("Redmi K70")&&report.contains("API 35"),"version and device");v(report.contains("未豁免")&&report.contains("不代表厂商"),"power not OEM assertion");v(c.opened.isEmpty()&&c.clipboard.writes==0,"reads have no side effects");c.power.ignoring=true;v(CloudBackgroundLogin.deviceReport(c).contains("已豁免"),"current power state");c.power.fail=true;c.packages.fail=true;report=CloudBackgroundLogin.deviceReport(c);v(report.contains("无法读取")&&report.contains("版本：未知"),"failed queries safe");v(CloudBackgroundLogin.deviceReport(null).contains("无法读取"),"null report safe");
  c=new Context();v(CloudBackgroundLogin.openSettings(c),"explicit settings");Intent i=c.opened.get(0);v(i.action.equals("android.settings.APPLICATION_DETAILS_SETTINGS")&&i.data.value.equals("package:com.sync.cinderbox")&&(i.flags&Intent.FLAG_ACTIVITY_NEW_TASK)!=0,"only own standard settings");c.failLaunch=true;v(!CloudBackgroundLogin.openSettings(c)&&!CloudBackgroundLogin.openSettings(null),"missing settings safe");
  c=new Context();v(!CloudBackgroundLogin.copyDiagnostics(c,"")&&!CloudBackgroundLogin.copyDiagnostics(c,null)&&c.clipboard.writes==0,"empty not copied");v(CloudBackgroundLogin.copyDiagnostics(c,"前台服务：运行中"),"explicit copy");v(c.clipboard.clip.text.endsWith("前台服务：运行中")&&c.clipboard.clip.label.equals("Cinderbox 登录诊断"),"exact diagnostic only");c.clipboard.fail=true;v(!CloudBackgroundLogin.copyDiagnostics(c,"x"),"clipboard failure");c.clipboard=null;v(!CloudBackgroundLogin.copyDiagnostics(c,"x")&&!CloudBackgroundLogin.copyDiagnostics(null,"x"),"missing clipboard safe");
  BackgroundLoginUiTest f=new BackgroundLoginUiTest();f.showBackgroundLoginHelp();v(f.shown==1&&f.context.opened.isEmpty()&&f.context.clipboard.writes==0,"help no setting/copy effect");v(f.dialog.title.equals("后台登录帮助")&&f.dialog.message.contains("无限制"),"help content");f.dialog.positive.onClick(f.dialog,1);v(f.context.opened.size()==1,"settings only after tap");f.dialog.neutral.onClick(f.dialog,0);v(f.context.clipboard.writes==0&&f.toast.contains("等待云进程"),"empty report guard");f.loginDiagnostics="前台服务：运行中\n0s 云进程已启动";f.dialog.neutral.onClick(f.dialog,0);v(f.context.clipboard.writes==1&&f.toast.contains("已复制"),"copy only after tap");
  f.started=false;f.dialog.positive.onClick(f.dialog,1);f.dialog.neutral.onClick(f.dialog,0);f.showBackgroundLoginHelp();v(f.context.opened.size()==1&&f.context.clipboard.writes==1&&f.shown==1,"stopped callbacks no-op");f.started=true;f.added=false;f.copyLoginDiagnostics();f.showBackgroundLoginHelp();v(f.shown==1&&f.context.clipboard.writes==1,"detached safe");f.added=true;f.context=null;f.copyLoginDiagnostics();f.showBackgroundLoginHelp();v(f.shown==1,"destroyed Context safe");
  f=new BackgroundLoginUiTest();f.restoreLoginDisplay();v(f.qrWanted,"return QR page accepts challenge");f.loginMethod="approve";f.restoreLoginDisplay();v(!f.qrWanted,"password page no QR");f.screen="list";f.loginMethod=LOGIN_QR;f.restoreLoginDisplay();v(!f.qrWanted,"list page no QR");
  System.out.println("PASS background login UI: "+checks+" assertions; production helper and 3 exact Fragment actions");
 }
}
'''

def run_review():
    source = (SOURCE / 'CloudFragment.java').read_text(encoding='utf-8')
    methods = []
    for name in METHODS:
        m = re.search(r'    private (?:void|boolean) ' + name + r'\(', source)
        assert m, name
        opening = source.index('{', m.end())
        end, depth = opening + 1, 1
        while depth:
            depth += (source[end] == '{') - (source[end] == '}')
            end += 1
        methods.append(source[m.start():end])
    src, out = BUILD / 'src', BUILD / 'classes'
    for name, content in STUBS.items():
        path = src / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
    java = src / 'com/sync/cinderbox/cloud/BackgroundLoginUiTest.java'
    java.parent.mkdir(parents=True, exist_ok=True)
    java.write_text(HARNESS.replace('__METHODS__', '\n'.join(methods)), encoding='utf-8')
    out.mkdir(parents=True, exist_ok=True)
    result = subprocess.run([str(theme.JAVA / 'javac.exe'), '--release', '11', '-encoding', 'UTF-8', '-d', str(out), str(SOURCE / 'CloudBackgroundLogin.java'), *map(str, sorted(src.rglob('*.java')))], capture_output=True, text=True, encoding='utf-8', errors='replace')
    (BUILD / 'compile.txt').write_text(result.stdout + result.stderr, encoding='utf-8')
    assert result.returncode == 0, result.stdout + result.stderr
    result = subprocess.run([str(theme.JAVA / 'java.exe'), '-cp', str(out), 'com.sync.cinderbox.cloud.BackgroundLoginUiTest'], capture_output=True, text=True, encoding='utf-8')
    (BUILD / 'run.txt').write_text(result.stdout + result.stderr, encoding='utf-8')
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'started=true;restoreLoginDisplay();' in source
    record = {'ok': True, 'assertions': int(re.search(r'(\d+) assertions', result.stdout)[1]), 'actual_fragment_methods': list(METHODS), 'device_used': False, 'real_steam_login': False, 'source_sha256': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in [SOURCE / 'CloudFragment.java', SOURCE / 'CloudBackgroundLogin.java', Path(__file__)]}}
    (BUILD / 'result.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(result.stdout.strip())
    return record

class BackgroundLoginUiTests(unittest.TestCase):
    def test_explicit_help_copy_settings_and_resume(self):
        self.assertTrue(run_review()['ok'])

if __name__ == '__main__':
    unittest.main()
