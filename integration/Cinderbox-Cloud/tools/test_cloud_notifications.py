"""Run production notification preferences with JVM Android doubles, then API 35 compile.

No APK, device, network request, real account, or Steam authentication is used.
The Fragment fixture executes exact production UI/lifecycle/action methods.
"""
from pathlib import Path
import hashlib
import json
import os
import re
import subprocess
import unittest

import test_cloud_theme as theme_test
from build_ui_classpath import prepare as prepare_ui_classpath

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "cloud-android/src/com/sync/cinderbox/cloud"
BUILD = ROOT / "build/notifications-validation"
FRAGMENT_METHODS = ("renderMore", "renderLogin", "loginOption", "renderLoginNotifications",
                    "updateNotificationViews", "openLoginNotifications", "onResume", "onRequestPermissionsResult")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def extract_methods(source):
    methods = []
    for name in FRAGMENT_METHODS:
        match = re.search(r"    (?:@Override )?(?:private|public) [\w<>]+ " + name + r"\(", source)
        if not match:
            raise AssertionError("Missing production method: " + name)
        opening = source.index("{", match.end())
        depth, end = 1, opening + 1
        while depth:
            depth += (source[end] == "{") - (source[end] == "}")
            end += 1
        methods.append(source[match.start():end])
    return "\n".join(methods)


STUBS = {
    "android/os/Build.java": """package android.os;public class Build {public static class VERSION {public static int SDK_INT=35;}}""",
    "android/content/pm/PackageManager.java": """package android.content.pm;public class PackageManager {public static final int PERMISSION_GRANTED=0,PERMISSION_DENIED=-1;}""",
    "android/net/Uri.java": """package android.net;public class Uri {public final String value;private Uri(String v){value=v;}public static Uri parse(String v){return new Uri(v);}public String toString(){return value;}}""",
    "android/provider/Settings.java": """package android.provider;public class Settings {
 public static final String ACTION_APP_NOTIFICATION_SETTINGS="android.settings.APP_NOTIFICATION_SETTINGS",ACTION_CHANNEL_NOTIFICATION_SETTINGS="android.settings.CHANNEL_NOTIFICATION_SETTINGS",ACTION_APPLICATION_DETAILS_SETTINGS="android.settings.APPLICATION_DETAILS_SETTINGS",EXTRA_APP_PACKAGE="android.provider.extra.APP_PACKAGE",EXTRA_CHANNEL_ID="android.provider.extra.CHANNEL_ID";}""",
    "android/content/Intent.java": """package android.content;import android.net.Uri;import java.util.*;public class Intent {
 public static final int FLAG_ACTIVITY_NEW_TASK=0x10000000;public String action;public Uri data;public int flags;public final Map<String,String> extras=new HashMap<>();
 public Intent(String action){this.action=action;}public Intent(String action,Uri data){this.action=action;this.data=data;}public Intent putExtra(String key,String value){extras.put(key,value);return this;}public Intent addFlags(int value){flags|=value;return this;}}""",
    "android/content/SharedPreferences.java": """package android.content;import java.util.*;public class SharedPreferences {
 public final Map<String,Boolean> values=new HashMap<>();public boolean fail;public int writes;
 public boolean getBoolean(String key,boolean fallback){if(fail)throw new SecurityException();return values.getOrDefault(key,fallback);}public Editor edit(){if(fail)throw new SecurityException();return new Editor();}
 public class Editor {public Editor putBoolean(String key,boolean value){if(fail)throw new SecurityException();writes++;values.put(key,value);return this;}public void apply(){if(fail)throw new SecurityException();}}}""",
    "android/content/Context.java": """package android.content;import java.util.*;import android.app.NotificationManager;public class Context {
 public static final int MODE_PRIVATE=0;public static final String NOTIFICATION_SERVICE="notification";public int permission=-1,failLaunches;public boolean failRead;public String prefsName;
 public NotificationManager manager=new NotificationManager();public final SharedPreferences prefs=new SharedPreferences();public final List<Intent> attempts=new ArrayList<>(),opened=new ArrayList<>();
 public int checkSelfPermission(String permission){if(failRead)throw new SecurityException();if(!permission.equals("android.permission.POST_NOTIFICATIONS"))throw new AssertionError("wrong permission");return this.permission;}
 public Object getSystemService(String key){if(failRead)throw new SecurityException();if(!key.equals(NOTIFICATION_SERVICE))throw new AssertionError();return manager;}
 public SharedPreferences getSharedPreferences(String name,int mode){if(mode!=MODE_PRIVATE)throw new AssertionError();prefsName=name;return prefs;}public String getPackageName(){return "com.sync.cinderbox";}
 public void startActivity(Intent intent){attempts.add(intent);if((intent.flags&Intent.FLAG_ACTIVITY_NEW_TASK)==0)throw new AssertionError("non-Activity Context requires NEW_TASK");if(failLaunches-->0)throw new SecurityException("no settings Activity");opened.add(intent);}}""",
    "android/app/NotificationChannel.java": """package android.app;public class NotificationChannel {public final int importance;public NotificationChannel(int value){importance=value;}public int getImportance(){return importance;}}""",
    "android/app/NotificationManager.java": """package android.app;public class NotificationManager {
 public static final int IMPORTANCE_NONE=0;public boolean enabled=true,fail;public NotificationChannel channel;public String queriedChannel;
 public boolean areNotificationsEnabled(){if(fail)throw new SecurityException();return enabled;}public NotificationChannel getNotificationChannel(String id){if(fail)throw new SecurityException();queriedChannel=id;return channel;}}""",
}


HELPER_HARNESS = r'''package com.sync.cinderbox.cloud;
import android.content.*;import android.app.*;import android.os.Build;import android.provider.Settings;
public class CloudNotificationsTest {
 static int checks;static void check(boolean value,String why){checks++;if(!value)throw new AssertionError(why);}
 static Context context(int sdk,boolean granted){Build.VERSION.SDK_INT=sdk;Context c=new Context();c.permission=granted?0:-1;return c;}
 static void lastAction(Context c,String action){check(c.opened.get(c.opened.size()-1).action.equals(action),"expected action "+action);}
 public static void main(String[] args){
  for(int sdk:new int[]{26,32}){Context c=context(sdk,false);check(CloudNotifications.state(c)==CloudNotifications.ENABLED,"pre-33 has no notification runtime gate");check(!CloudNotifications.canRequestPermission(c,true),"pre-33 never requests POST_NOTIFICATIONS");c.manager.enabled=false;check(CloudNotifications.state(c)==CloudNotifications.APP_OFF,"pre-33 app toggle read");check(CloudNotifications.openSettings(c),"pre-33 app settings opens");lastAction(c,Settings.ACTION_APP_NOTIFICATION_SETTINGS);check(c.prefs.writes==0,"reading/opening never saves permission attempt");}
  for(int sdk:new int[]{33,35}){Context c=context(sdk,false);check(CloudNotifications.state(c)==CloudNotifications.PERMISSION_OFF,"33+ actual permission is checked");check(CloudNotifications.canRequestPermission(c,false),"first explicit click may request");check(c.prefs.writes==0,"eligibility is readonly");check(CloudNotifications.markPermissionRequested(c),"attempt persisted");check(!CloudNotifications.canRequestPermission(c,false),"fixed denial or dismissal routes to settings");check(CloudNotifications.canRequestPermission(c,true),"rationale allows new user-initiated request");check(c.prefs.values.size()==1&&c.prefs.values.get("permission_requested"),"only nonsecret attempt boolean is saved");check(CloudNotifications.openSettings(c),"denied app settings opens");lastAction(c,Settings.ACTION_APP_NOTIFICATION_SETTINGS);c.permission=0;check(CloudNotifications.state(c)==CloudNotifications.ENABLED,"grant takes effect without recreation");check(!CloudNotifications.canRequestPermission(c,true),"grant suppresses runtime requests");}
  Context c=context(35,true);check(CloudNotifications.state(c)==CloudNotifications.ENABLED,"not-yet-created channel is not blocked");check(CloudService.CHANNEL.equals(c.manager.queriedChannel),"checks original auth channel");
  c.manager.channel=new NotificationChannel(0);check(CloudNotifications.state(c)==CloudNotifications.CHANNEL_OFF,"channel disabled despite app grant");check(CloudNotifications.openSettings(c),"blocked channel opens its settings");lastAction(c,Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS);Intent channel=c.opened.get(0);check(channel.extras.get(Settings.EXTRA_APP_PACKAGE).equals(c.getPackageName())&&channel.extras.get(Settings.EXTRA_CHANNEL_ID).equals(CloudService.CHANNEL),"channel route carries exact package and original channel");
  c.manager.enabled=false;check(CloudNotifications.state(c)==CloudNotifications.APP_OFF,"app-level denial takes precedence over channel");check(CloudNotifications.openSettings(c),"app toggle can be restored");lastAction(c,Settings.ACTION_APP_NOTIFICATION_SETTINGS);
  c=context(35,true);c.manager.channel=new NotificationChannel(0);c.failLaunches=1;check(CloudNotifications.openSettings(c)&&c.attempts.size()==2,"channel launch failure falls back once to app notifications");lastAction(c,Settings.ACTION_APP_NOTIFICATION_SETTINGS);
  c=context(35,true);c.manager.channel=new NotificationChannel(0);c.failLaunches=2;check(CloudNotifications.openSettings(c)&&c.attempts.size()==3,"channel and app launch failure falls back to app details");lastAction(c,Settings.ACTION_APPLICATION_DETAILS_SETTINGS);check(c.opened.get(0).data.toString().equals("package:"+c.getPackageName()),"details route scoped to this app");
  c=context(32,true);c.failLaunches=1;check(CloudNotifications.openSettings(c)&&c.attempts.size()==2,"API32 settings fallback");lastAction(c,Settings.ACTION_APPLICATION_DETAILS_SETTINGS);
  c=context(35,true);c.failLaunches=5;check(!CloudNotifications.openSettings(c)&&c.attempts.size()==2,"no Activity handles settings: fail safely after bounded fallbacks");
  c=context(35,true);c.manager=null;check(CloudNotifications.state(c)==CloudNotifications.UNKNOWN,"missing manager handled");check(CloudNotifications.openSettings(c),"missing manager still permits system settings");
  c=context(35,true);c.manager.fail=true;check(CloudNotifications.state(c)==CloudNotifications.UNKNOWN,"OEM state read failure handled");
  c=context(35,false);c.failRead=true;check(CloudNotifications.state(c)==CloudNotifications.UNKNOWN&&!CloudNotifications.canRequestPermission(c,true),"permission read failure is conservative");
  c=context(35,false);c.prefs.fail=true;check(!CloudNotifications.canRequestPermission(c,false)&&!CloudNotifications.markPermissionRequested(c),"unavailable preferences never cause repeated prompting");
  check(CloudNotifications.state(null)==CloudNotifications.UNKNOWN&&!CloudNotifications.canRequestPermission(null,true)&&!CloudNotifications.markPermissionRequested(null)&&!CloudNotifications.openSettings(null),"null Context safe in every helper operation");
  for(int state:new int[]{CloudNotifications.PERMISSION_OFF,CloudNotifications.APP_OFF,CloudNotifications.CHANNEL_OFF})check(CloudNotifications.actionTitle(state).equals("开启登录通知")&&CloudNotifications.description(state).contains("仍可继续登录"),"disabled state gives everyday action and does not block login");
  check(CloudNotifications.actionTitle(CloudNotifications.ENABLED).equals("通知设置")&&CloudNotifications.description(CloudNotifications.ENABLED).contains("已开启"),"enabled state exposes settings");
  System.out.println("PASS CloudNotifications: "+checks+" assertions; complete production helper, Android JVM doubles");
 }
}
'''


FRAGMENT_HARNESS = r'''package com.sync.cinderbox.cloud;
import java.util.*;import android.content.Context;import android.os.Build;
class LifecycleBase {int superResumes,superCallbacks;public void onResume(){superResumes++;}public void onRequestPermissionsResult(int c,String[] p,int[] r){superCallbacks++;}}
public class CloudNotificationsFragmentTest extends LifecycleBase {
 static final String LIST="list",MORE="more",LOGIN="login",ADVANCED="advanced",LOGIN_CHOOSE="choose",LOGIN_QR="qr",LOGIN_APPROVE="approve",LOGIN_GUARD="guard";static int checks;
 Context context=new Context();boolean added=true,hasActivity=true,started=true,authenticated,busy,notificationRequestPending,localAccountDesktopConfirmed,localAccountMobileConfirmed,rationale,failRequest;
 String screen=MORE,loginMethod=LOGIN_CHOOSE,steamId="",boundAccount="",platform="desktop",note="ready";
 int requests,renders,sensitiveClears,ipc;String requestedPermission="",toast="";int requestedCode;LinearLayout page=new LinearLayout(),guardCard,guardCodeControls,notificationCard;TextView notificationStatus,statusText,accountTitle,accountDetails,loginStatus,guardTitle,guardStatus;Button notificationAction,guardCodeSwitch;ImageView qrImage;EditText username=new EditText("synthetic-user"),password=new EditText("synthetic-password"),guard;final List<Button> guarded=new ArrayList<>();
 static class View {static final int VISIBLE=0,GONE=8;int visibility=VISIBLE;interface OnClickListener {void onClick(View v);}void setVisibility(int v){visibility=v;}}
 static class TextView extends View {String text="";void setText(String value){text=value;}}
 static class Button extends TextView {boolean enabled=true;View.OnClickListener click;void setEnabled(boolean v){enabled=v;}void setTextColor(int c){}void performClick(){if(enabled)click.onClick(this);}}
 static class EditText extends TextView {EditText(String value){text=value;}}
 static class LinearLayout extends View {final List<View> children=new ArrayList<>();LinearLayout(){}LinearLayout(Object context){}void setOrientation(int o){}void addView(View v){children.add(v);}void addView(View v,LayoutParams p){children.add(v);}static class LayoutParams {int gravity,topMargin,bottomMargin;LayoutParams(int w,int h){}}}
 static class ImageView extends View {ImageView(Object context){}static class ScaleType {static final int FIT_CENTER=1;}void setAdjustViewBounds(boolean b){}void setScaleType(int t){}void setSaveEnabled(boolean b){}void setContentDescription(String s){}}
 static class InputType {static final int TYPE_CLASS_TEXT=1,TYPE_TEXT_VARIATION_VISIBLE_PASSWORD=2,TYPE_TEXT_VARIATION_PASSWORD=4,TYPE_TEXT_FLAG_CAP_CHARACTERS=8;}static class Gravity {static final int CENTER_HORIZONTAL=1;}
 Context getContext(){return context;}Object getActivity(){return hasActivity?this:null;}boolean isAdded(){return added;}
 boolean shouldShowRequestPermissionRationale(String p){check(p.equals(CloudNotifications.PERMISSION),"only notification rationale");return rationale;}
 void requestPermissions(String[] p,int code){requests++;requestedCode=code;check(p.length==1,"one permission only");requestedPermission=p[0];if(failRequest)throw new IllegalStateException("detached while requesting");}
 LinearLayout card(LinearLayout parent){return card(parent,false);}LinearLayout card(LinearLayout parent,boolean outlined){LinearLayout c=new LinearLayout();parent.addView(c);return c;}
 TextView text(LinearLayout parent,String value,int size,String role){return text(parent,value,size,role,false);}TextView text(LinearLayout parent,String value,int size,String role,boolean bold){TextView t=new TextView();t.setText(value);parent.addView(t);return t;}
 Button cardTextButton(String title,View.OnClickListener l){return button(title,l,false);}Button textButton(String title,View.OnClickListener l){return button(title,l,false);}Button button(String title,View.OnClickListener l,boolean protect){Button b=new Button();b.text=title;b.click=l;return b;}
 Object requireContext(){return context;}int dp(int value){return value;}String friendlyMessage(String value){return value;}String loginMethodTitle(){return loginMethod;}String guardPrompt(){return "验证";}void updateGuardViews(){}boolean handleBack(){return false;}void selectLoginMethod(String value){loginMethod=value;}void startQrLogin(){ipc++;}void startPasswordLogin(){ipc++;}void submitGuardCode(){ipc++;}void switchToGuardCode(){ipc++;}void showBackgroundLoginHelp(){}EditText edit(LinearLayout parent,String hint,int type){EditText e=new EditText("");parent.addView(e);return e;}
 void subheading(String s){text(page,s,24,"text.primary");}void openLogin(){screen=LOGIN;}String platformName(){return "电脑版";}void confirmBind(){}void confirmClaim(){}void confirmImport(){}int uiColor(String role){return 0;}void navigate(String s){screen=s;renders++;}void toast(String s){toast=s;}void confirm(String t,String m,boolean d,Runnable r){}Object base(){return new Object();}boolean send(String op,Object b,boolean modal){ipc++;return true;}
__METHODS__
 static void check(boolean v,String why){checks++;if(!v)throw new AssertionError(why);}
 static boolean has(View v,String text){if(v instanceof TextView&&((TextView)v).text.equals(text))return true;if(v instanceof LinearLayout)for(View c:((LinearLayout)v).children)if(has(c,text))return true;return false;}
 static CloudNotificationsFragmentTest fixture(int sdk,boolean granted){Build.VERSION.SDK_INT=sdk;CloudNotificationsFragmentTest f=new CloudNotificationsFragmentTest();f.context.permission=granted?0:-1;f.renderMore();return f;}
 void callback(){onRequestPermissionsResult(CloudNotifications.REQUEST_CODE,new String[]{CloudNotifications.PERMISSION},new int[]{context==null?-1:context.permission});}
 public static void main(String[] args){
  CloudNotificationsFragmentTest f=fixture(35,false);check(has(f.page,"登录通知")&&f.notificationAction.text.equals("开启登录通知"),"real More page renders notification status/action");check(f.requests==0&&f.context.attempts.isEmpty()&&f.context.prefs.writes==0,"render never requests, opens settings, or writes preference");
  f.onResume();check(f.requests==0&&f.context.attempts.isEmpty()&&f.superResumes==1,"resume is readonly and preserves parent lifecycle");
  f.notificationAction.performClick();check(f.requests==1&&f.notificationRequestPending&&!f.notificationAction.enabled&&f.requestedCode==CloudNotifications.REQUEST_CODE&&f.requestedPermission.equals(CloudNotifications.PERMISSION),"explicit button click requests only POST_NOTIFICATIONS");
  f.openLoginNotifications();f.notificationAction.performClick();check(f.requests==1&&f.context.attempts.isEmpty(),"rapid repeated click cannot duplicate in-flight permission request");
  f.callback();check(!f.notificationRequestPending&&f.notificationAction.enabled&&f.context.attempts.isEmpty(),"denial only refreshes; no automatic settings redirect or retry");
  f.notificationAction.performClick();check(f.requests==1&&f.context.opened.size()==1,"fixed denial next explicit click opens system settings");
  TextView originalStatus=f.notificationStatus;Button originalAction=f.notificationAction;LinearLayout originalPage=f.page;f.context.permission=0;f.onResume();check(f.notificationStatus==originalStatus&&f.notificationAction==originalAction&&f.page==originalPage&&f.notificationStatus.text.contains("已开启")&&f.notificationAction.text.equals("通知设置")&&f.notificationCard.visibility==View.VISIBLE,"return refresh changes existing labels without rebuilding and enabled More retains settings card");
  check(f.renders==0&&f.sensitiveClears==0&&f.ipc==0&&f.username.text.equals("synthetic-user")&&f.password.text.equals("synthetic-password"),"notification flow never authenticates, clears inputs, or replays credentials");
  f.notificationAction.performClick();check(f.requests==1&&f.context.opened.size()==2,"granted permission click opens settings rather than requesting again");
  f=fixture(35,false);f.notificationAction.performClick();f.callback();f.rationale=true;f.notificationAction.performClick();check(f.requests==2&&f.context.attempts.isEmpty(),"retryable denial prompts only on another explicit click");f.context.permission=0;f.callback();check(f.notificationStatus.text.contains("已开启")&&f.superCallbacks==2,"grant callback reads actual permission and preserves parent lifecycle");
  f.notificationRequestPending=true;f.onRequestPermissionsResult(999,new String[0],new int[0]);check(f.notificationRequestPending,"unrelated permission callback leaves in-flight state alone");
  f.notificationStatus=null;f.notificationAction=null;f.callback();f.onResume();check(!f.notificationRequestPending&&f.ipc==0,"late permission result after destroyed view safely ends pending state");
  f=fixture(35,false);f.screen=LOGIN;f.page=new LinearLayout();f.renderLogin();check(has(f.page,"登录通知")&&f.notificationCard.visibility==View.VISIBLE&&has(f.page,"扫码登录")&&has(f.page,"密码登录·手机确认")&&has(f.page,"密码登录·验证码")&&f.requests==0&&f.context.attempts.isEmpty()&&f.ipc==0,"chooser exposes disabled notification card before all three options without prompting or authenticating");
  check(f.page.children.indexOf(f.page.children.stream().filter(v->has(v,"登录通知")).findFirst().get())<f.page.children.indexOf(f.page.children.stream().filter(v->has(v,"扫码登录")).findFirst().get()),"notification card precedes the three login options");f.notificationAction.performClick();check(f.requests==1&&f.notificationRequestPending&&f.ipc==0,"chooser notification button requests only notification permission on explicit click");f.callback();check(f.ipc==0&&f.screen.equals(LOGIN)&&f.loginMethod.equals(LOGIN_CHOOSE)&&f.notificationCard.visibility==View.VISIBLE,"notification denial leaves chooser visible and authentication untouched");
  f.rationale=true;f.notificationAction.performClick();f.context.permission=0;LinearLayout chooserCard=f.notificationCard,chooserPage=f.page;f.callback();check(f.notificationCard==chooserCard&&f.notificationCard.visibility==View.GONE&&f.page==chooserPage&&f.renders==0&&f.ipc==0,"grant callback hides the entire chooser card with no placeholder or page rebuild");
  f.context.manager.enabled=false;f.onResume();check(f.notificationCard==chooserCard&&f.notificationCard.visibility==View.VISIBLE&&f.notificationAction.text.equals("开启登录通知")&&f.renders==0&&f.ipc==0,"returning after system notification disable reveals same chooser card without rendering/authentication");
  f=fixture(35,true);f.screen=LOGIN;f.page=new LinearLayout();f.renderLogin();check(f.notificationCard.visibility==View.GONE&&f.requests==0&&f.context.attempts.isEmpty()&&f.ipc==0,"initially enabled chooser has no visible notification card or settings button");f.context.manager=null;f.onResume();check(f.notificationCard.visibility==View.VISIBLE&&f.notificationAction.text.equals("通知设置"),"unknown notification state keeps an accessible chooser settings entry");
  for(String method:new String[]{LOGIN_QR,LOGIN_APPROVE,LOGIN_GUARD}){f=fixture(35,false);f.screen=LOGIN;f.loginMethod=method;f.page=new LinearLayout();f.notificationStatus=null;f.notificationAction=null;f.renderLogin();Object original=f.page;EditText originalPassword=f.password;String draft=originalPassword.text;f.onResume();f.openLoginNotifications();check(!has(f.page,"登录通知")&&f.requests==0&&f.context.attempts.isEmpty()&&f.ipc==0&&f.page==original&&f.password==originalPassword&&f.password.text.equals(draft),"login subform hides notification entry and resume/action cannot prompt, rebuild, or clear inputs: "+method);}
  for(int sdk:new int[]{26,32}){f=fixture(sdk,false);f.notificationAction.performClick();check(f.requests==0&&f.context.opened.size()==1,"pre-33 explicit button goes straight to system notification settings");}
  f=fixture(35,false);f.hasActivity=false;f.openLoginNotifications();check(f.requests==0&&f.context.attempts.isEmpty(),"no Activity: no request or settings launch");
  f=fixture(35,false);f.added=false;f.openLoginNotifications();f.onResume();check(f.requests==0&&f.context.attempts.isEmpty(),"detached Fragment safe");
  f=fixture(35,false);f.started=false;f.openLoginNotifications();check(f.requests==0&&f.context.attempts.isEmpty(),"stopped Fragment action rejected");
  f=fixture(35,false);f.context=null;f.onResume();f.openLoginNotifications();f.callback();check(f.requests==0&&!f.notificationRequestPending,"null Context safe across action, result and resume");
  f=fixture(35,false);f.failRequest=true;f.notificationAction.performClick();check(f.requests==1&&!f.notificationRequestPending&&f.context.opened.size()==1&&f.notificationAction.enabled,"lifecycle request exception falls back safely and reenables action");
  f=fixture(35,true);f.context.failLaunches=10;f.notificationAction.performClick();check(f.requests==0&&f.toast.contains("手机设置")&&f.ipc==0,"missing system settings Activity produces manual guidance without auth IPC");
  f=fixture(35,false);f.context.prefs.fail=true;f.notificationAction.performClick();check(f.requests==0&&f.context.opened.size()==1,"unpersistable attempt conservatively opens settings");
  System.out.println("PASS CloudNotificationsFragment: "+checks+" assertions; 8 exact production methods, JVM view/lifecycle doubles");
 }
}
'''


def run_jvm():
    src = BUILD / "jvm-src"
    for name, body in STUBS.items():
        target = src / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    service = (SOURCE / "CloudService.java").read_text(encoding="utf-8")
    channel = re.search(r'    static final String CHANNEL="([^"]+)";', service).group(1)
    package = src / "com/sync/cinderbox/cloud"
    package.mkdir(parents=True, exist_ok=True)
    (package / "CloudService.java").write_text(
        'package com.sync.cinderbox.cloud;final class CloudService {static final String CHANNEL="' + channel + '";}', encoding="utf-8")
    fragment = (SOURCE / "CloudFragment.java").read_text(encoding="utf-8")
    methods = extract_methods(fragment)
    (package / "CloudNotificationsTest.java").write_text(HELPER_HARNESS, encoding="utf-8")
    (package / "CloudNotificationsFragmentTest.java").write_text(FRAGMENT_HARNESS.replace("__METHODS__", methods), encoding="utf-8")
    classes = BUILD / "jvm-classes"
    classes.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(theme_test.JAVA / "javac.exe"), "--release", "11", "-encoding", "UTF-8", "-d", str(classes),
                    str(SOURCE / "CloudNotifications.java"), *map(str, sorted(src.rglob("*.java")))], check=True, cwd=ROOT)
    records = {}
    for name, key, scope in [
        ("CloudNotificationsTest", "helper_jvm", "Complete production helper; fake Android permission/preferences/notification/settings APIs; no device or real notifications."),
        ("CloudNotificationsFragmentTest", "fragment_jvm", "Eight exact extracted production More/login chooser/action/refresh/lifecycle methods; fake views and lifecycle; no Android rendering or real activity."),
    ]:
        result = subprocess.run([str(theme_test.JAVA / "java.exe"), "-cp", str(classes), "com.sync.cinderbox.cloud." + name],
                                cwd=ROOT, text=True, encoding="utf-8", capture_output=True)
        assert result.returncode == 0, result.stdout + result.stderr
        print(result.stdout.strip())
        records[key] = {"passed": True, "assertions": int(re.search(r"(\d+) assertions", result.stdout).group(1)),
                        "result": result.stdout.strip(), "scope": scope}
    records["fragment_jvm"].update(methods=list(FRAGMENT_METHODS), extracted_methods_sha256=hashlib.sha256(methods.encode()).hexdigest())
    assert channel == "cinderbox_steam_auth", "Never rename a notification channel to bypass user choices"
    assert 'notificationCard=null;' in fragment and 'notificationStatus=null;' in fragment and 'notificationAction=null;' in fragment
    assert fragment.count('requestPermissions(') == 1, "Only the explicit notification action may request permission"
    assert fragment.count('openLoginNotifications()') == 2, "Only the shared notification card button invokes the action"
    assert fragment.count('renderLoginNotifications(page);') == 2, "Settings and login chooser share the same card"
    assert fragment.count('CloudNotifications.markPermissionRequested(') == 1
    return records


def run_android_compile():
    android = theme_test.ANDROID
    network = ROOT / "cloud-network/build/network.jar"
    runtime = json.loads((ROOT / "cloud-network/build/runtime-jars.json").read_text(encoding="utf-8"))
    zxing = sorted((ROOT.parent / ".tools/gradle-cache/caches/modules-2/files-2.1/com.google.zxing/core/3.5.3").rglob("*.jar"))
    if len(zxing) != 1:
        raise AssertionError("Expected one pinned ZXing compile dependency")
    classpath = [android, network, *prepare_ui_classpath(), *map(Path, runtime["runtime_jars"]), *zxing]
    production = sorted((ROOT / "cloud-core/src/main/java").rglob("*.java")) + sorted((ROOT / "cloud-android/src").rglob("*.java"))
    before = {p.relative_to(ROOT).as_posix(): sha(p) for p in production}
    out = BUILD / "android-compile"
    out.mkdir(parents=True, exist_ok=True)
    result = subprocess.run([str(theme_test.JAVA / "javac.exe"), "-J-Duser.language=en", "--release", "11", "-encoding", "UTF-8",
                             "-cp", os.pathsep.join(map(str, classpath)), "-d", str(out), *map(str, production)],
                            cwd=ROOT, text=True, encoding="utf-8", errors="replace", capture_output=True)
    (BUILD / "android-compile.txt").write_text(result.stdout + result.stderr, encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr
    assert before == {p.relative_to(ROOT).as_posix(): sha(p) for p in production}, "Production input changed during compilation"
    count = len(list(out.rglob("*.class")))
    print(f"PASS Android35 production compile: {count} classes including complete CloudFragment, CloudNotifications, CloudService")
    return {"passed": True, "compiled_class_count": count, "android_jar_sha256": sha(android),
            "source_sha256": before, "compile_classpath_sha256": {str(p): sha(p) for p in classpath},
            "scope": "Compile-only complete production cloud-android and cloud-core sources against Android 35 and pinned dependencies. No APK build, device, Steam, or account access."}


def run_review():
    BUILD.mkdir(parents=True, exist_ok=True)
    report = {"passed": False, "source_sha256": {p.relative_to(ROOT).as_posix(): sha(p) for p in [
        SOURCE / "CloudFragment.java", SOURCE / "CloudNotifications.java", SOURCE / "CloudService.java", Path(__file__)]}}
    try:
        report.update(run_jvm())
        report["android35_compile"] = run_android_compile()
        report["passed"] = True
    finally:
        (BUILD / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


class NotificationTests(unittest.TestCase):
    def test_actual_notification_helper_fragment_and_android35_compile(self):
        self.assertTrue(run_review()["passed"])


if __name__ == "__main__":
    unittest.main()
