"""Real Hooks/Paths lifecycle tests, fake Android, no network/device."""
from pathlib import Path
import json, subprocess
ROOT=next(p for p in Path(__file__).resolve().parents if (p/'cloud-android/src').is_dir());BASE=ROOT/'build/review-harnesses/hooks'
SRC=BASE/'src';OUT=BASE/'classes'
files={
'android/content/res/AssetManager.java':'''package android.content.res;public class AssetManager {public java.io.InputStream open(String path)throws java.io.IOException{throw new java.io.IOException("No assets in lifecycle fixture");}}''',
'android/content/Context.java':'''package android.content;import java.io.*;import android.content.res.AssetManager;public class Context {public static final int BIND_AUTO_CREATE=1;public File files;public String getPackageName(){return "com.sync.cinderbox";}public File getFilesDir(){return files;}public Context getApplicationContext(){return this;}public SharedPreferences getSharedPreferences(String n,int m){return (k,d)->d;}public AssetManager getAssets(){return null;}public boolean bindService(Intent i,ServiceConnection c,int f){return false;}public void unbindService(ServiceConnection c){}}''',
'android/content/SharedPreferences.java':'''package android.content;public interface SharedPreferences {String getString(String k,String d);default long getLong(String k,long d){return d;}}''',
'android/content/ContextWrapper.java':'''package android.content;public class ContextWrapper extends Context {public Context getBaseContext(){return this;}}''',
'android/content/Intent.java':'''package android.content;public class Intent {public String platform;public Intent(Context c,Class<?> k){}public Intent putExtra(String k,String v){platform=v;return this;}}''',
'android/content/ComponentName.java':'''package android.content;public class ComponentName {}''',
'android/content/ServiceConnection.java':'''package android.content;import android.os.IBinder;public interface ServiceConnection {void onServiceConnected(ComponentName n,IBinder b);void onServiceDisconnected(ComponentName n);default void onBindingDied(ComponentName n){}default void onNullBinding(ComponentName n){}}''',
'android/content/DialogInterface.java':'''package android.content;public interface DialogInterface {interface OnClickListener{void onClick(DialogInterface d,int w);}interface OnCancelListener{void onCancel(DialogInterface d);}}''',
'android/os/Looper.java':'''package android.os;public class Looper {static final Looper MAIN=new Looper();static final Thread OWNER=Thread.currentThread();public static Looper getMainLooper(){return MAIN;}public static Looper myLooper(){return Thread.currentThread()==OWNER?MAIN:new Looper();}}''',
'android/os/Handler.java':'''package android.os;import java.util.*;public class Handler {public interface Callback{boolean handleMessage(Message m);}static final ArrayList<Runnable> q=new ArrayList<>();public Handler(Looper l){}public Handler(Looper l,Callback c){}public boolean postDelayed(Runnable r,long d){q.add(r);return true;}public void removeCallbacks(Runnable r){q.remove(r);}public static void drain(){ArrayList<Runnable>x=new ArrayList<>(q);q.clear();for(Runnable r:x)r.run();}}''',
'android/os/Bundle.java':'''package android.os;import java.util.*;public class Bundle {final Map<String,String>x=new HashMap<>();public void putString(String k,String v){x.put(k,v);}public String getString(String k,String d){return x.getOrDefault(k,d);}public String getString(String k){return x.get(k);}}''',
'android/os/Message.java':'''package android.os;public class Message {public int what;public Bundle getData(){return new Bundle();}}''',
'android/os/IBinder.java':'''package android.os;public interface IBinder {}''',
'android/os/Messenger.java':'''package android.os;public class Messenger {public Messenger(Handler h){}public Messenger(IBinder b){}public void send(Message m){}}''',
'android/os/Environment.java':'''package android.os;import java.io.*;public class Environment {public static File getExternalStorageDirectory(){return new File(System.getProperty("java.io.tmpdir"),"unused-external");}}''',
'android/view/View.java':'''package android.view;import android.content.Context;public class View {Context c;public boolean enabled=true;public View(Context x){c=x;}public Context getContext(){return c;}public int getId(){return 0;}public void setEnabled(boolean v){enabled=v;}public boolean performClick(){return false;}public Object getParent(){return null;}public interface OnClickListener {void onClick(View v);}}''',
'android/view/ViewTreeObserver.java':'''package android.view;public class ViewTreeObserver {public interface OnGlobalLayoutListener {void onGlobalLayout();}public interface OnWindowFocusChangeListener{void onWindowFocusChanged(boolean f);}public void addOnGlobalLayoutListener(OnGlobalLayoutListener l){}public void addOnWindowFocusChangeListener(OnWindowFocusChangeListener l){}}''',
'android/view/Window.java':'''package android.view;public class Window {public static class Decor extends View {public Decor(){super(null);}public ViewTreeObserver getViewTreeObserver(){return new ViewTreeObserver();}}public Decor getDecorView(){return new Decor();}}''',
'android/widget/LinearLayout.java':'''package android.widget;import android.view.View;public class LinearLayout extends View {public LinearLayout(){super(null);}public View findViewWithTag(String s){return null;}public void addView(View v,LayoutParams p){}public static class LayoutParams{public LayoutParams(int a,int b){}}}''',
'android/widget/Button.java':'''package android.widget;import android.view.View;import android.content.Context;public class Button extends View {public Button(Context c){super(c);}public void setTag(String s){}public void setText(String s){}public void setOnClickListener(OnClickListener l){}}''',
'android/app/Activity.java':'''package android.app;import android.content.*;import android.view.*;public class Activity extends ContextWrapper {public boolean finishing,destroyed,focused=true,changing;public Application app;public boolean isFinishing(){return finishing;}public boolean isDestroyed(){return destroyed;}public boolean hasWindowFocus(){return focused;}public boolean isChangingConfigurations(){return changing;}public Application getApplication(){return app;}public Window getWindow(){return new Window();}public View findViewById(int id){return null;}public void startActivity(Intent i){}}''',
'android/app/Application.java':'''package android.app;import android.content.Context;import android.os.Bundle;public class Application extends Context {public ActivityLifecycleCallbacks callbacks;public int registrations;public void registerActivityLifecycleCallbacks(ActivityLifecycleCallbacks c){callbacks=c;registrations++;}public interface ActivityLifecycleCallbacks {void onActivityCreated(Activity a,Bundle s);void onActivityStarted(Activity a);void onActivityResumed(Activity a);void onActivityPaused(Activity a);void onActivityStopped(Activity a);void onActivitySaveInstanceState(Activity a,Bundle s);void onActivityDestroyed(Activity a);}}''',
'android/app/AlertDialog.java':'''package android.app;import android.content.*;public class AlertDialog {public static class Builder {public Builder(Activity a){}public Builder setTitle(String s){return this;}public Builder setMessage(String s){return this;}public Builder setPositiveButton(String s,DialogInterface.OnClickListener l){return this;}public Builder setNegativeButton(String s,DialogInterface.OnClickListener l){return this;}public Builder setOnCancelListener(DialogInterface.OnCancelListener l){return this;}public AlertDialog show(){return new AlertDialog();}}}''',
'com/sync/cinderbox/cloud/CloudNavigation.java':'''package com.sync.cinderbox.cloud; public class CloudNavigation { public static void install(android.app.Activity a,android.os.Bundle b){} public static void destroy(android.app.Activity a){} public static void open(android.app.Activity a){} }''',
'com/sync/cinderbox/cloud/CloudActivity.java':'''package com.sync.cinderbox.cloud;public class CloudActivity extends android.app.Activity {}''',
'com/sync/cinderbox/cloud/CloudService.java':'''package com.sync.cinderbox.cloud;public class CloudService {}''',
'com/sync/cinderbox/cloud/CloudRuntime.java':'''package com.sync.cinderbox.cloud;public class CloudRuntime {static boolean safe(String s){return true;}}''',
'com/sync/cinderbox/cloud/CloudIpc.java':'''package com.sync.cinderbox.cloud;import android.os.*;public class CloudIpc {static final int RESPONSE=1;static Message request(String s,Bundle b,Messenger r){return new Message();}static Bundle result(String op,String status,String message){Bundle b=new Bundle();b.putString("status",status);b.putString("message",message);return b;}}''',
'com/game/cinderbox/launcher/LauncherActivity.java':'''package com.game.cinderbox.launcher;public class LauncherActivity extends android.app.Activity {}''',
'crc6457ada2a4a424b996/MainActivity.java':'''package crc6457ada2a4a424b996;public class MainActivity extends android.app.Activity {}''',
'com/sync/cinderbox/cloud/HooksReviewTest.java':r'''package com.sync.cinderbox.cloud;
import android.app.*;import android.os.*;import android.view.*;import java.lang.reflect.*;import java.nio.channels.*;import java.nio.file.*;
import com.game.cinderbox.launcher.LauncherActivity;import crc6457ada2a4a424b996.MainActivity;
public class HooksReviewTest {
 static int checks;static Field current;static Class<?> type;static Application app;static Constructor<?> ctor;static Method cancel,settle;
 static void ok(boolean v,String s){checks++;if(!v)throw new AssertionError(s);}
 static void denied(Activity a,String label){boolean rejected=false;try{CloudHooks.requireGameLease(a);}catch(IllegalStateException e){rejected=e.getMessage().contains("游戏启动保护");}ok(rejected,label);}
 static void flag(Object f,String k,boolean v)throws Exception {Field x=type.getDeclaredField(k);x.setAccessible(true);x.setBoolean(f,v);}
 static Object flow(LauncherActivity a,boolean claimed)throws Exception {CloudPaths.LaunchLease lease=CloudPaths.beginLaunch(a);CloudPaths.preparePreflight(lease);if(claimed)CloudPaths.claimLaunch(lease);Object f=ctor.newInstance(a,new View(a),"desktop",lease);current.set(null,f);return f;}
 static CloudPaths.LaunchLease lease(Object f)throws Exception {Field x=type.getDeclaredField("lease");x.setAccessible(true);return (CloudPaths.LaunchLease)x.get(f);}
 static LauncherActivity launcher()throws Exception {LauncherActivity a=new LauncherActivity();a.files=Files.createTempDirectory("hooks-lease-").toFile();a.app=app;return a;}
 static MainActivity game(LauncherActivity a){MainActivity g=new MainActivity();g.files=a.files;g.app=app;return g;}
 static void ready(Object f)throws Exception {flag(f,"preflightPassed",true);flag(f,"nativeRequested",true);flag(f,"nativeReturned",true);}
 static void ended(LauncherActivity a,Object f,String label)throws Exception {ok(!CloudPaths.claimed(lease(f)),label+" lease closed");FileLock l=CloudPaths.lock(a);ok(l!=null,label+" ordinary transaction released");CloudPaths.unlock(l);}
 public static void main(String[] args)throws Exception {
  current=CloudHooks.class.getDeclaredField("current");current.setAccessible(true);type=Class.forName("com.sync.cinderbox.cloud.CloudHooks$Flow");ctor=type.getDeclaredConstructors()[0];ctor.setAccessible(true);
  cancel=CloudHooks.class.getDeclaredMethod("cancel",type);cancel.setAccessible(true);settle=CloudHooks.class.getDeclaredMethod("settleNative",type,long.class);settle.setAccessible(true);
  app=new Application();LauncherActivity a=launcher();CloudHooks.install(a);CloudHooks.install(a);CloudHooks.install(launcher());ok(app.registrations==1,"one global lifecycle observer");
  denied(game(a),"direct/restored Activity denied without flow");
  Object f=flow(a,true);denied(game(a),"preflight missing denied");flag(f,"preflightPassed",true);denied(game(a),"native dispatch missing denied");flag(f,"nativeRequested",true);denied(new Activity(),"wrong Activity denied");
  flag(f,"nativeReturned",true);MainActivity first=game(a);CloudHooks.requireGameLease(first);ok(CloudPaths.claimed(lease(f)),"valid initial game keeps claimed lease");
  CloudHooks.requireGameLease(first);ok(true,"same instance onCreate is idempotent");denied(game(a),"second game instance denied");
  final boolean[] background={false};Thread t=new Thread(()->{try{CloudHooks.requireGameLease(first);}catch(IllegalStateException e){background[0]=true;}});t.start();t.join();ok(background[0],"off-main invocation denied");
  app.callbacks.onActivityPaused(first);app.callbacks.onActivityStopped(first);app.callbacks.onActivityResumed(a);Handler.drain();ok(CloudPaths.claimed(lease(f)),"game background plus launcher resume never releases");
  app.callbacks.onActivityDestroyed(new CloudActivity());ok(CloudPaths.claimed(lease(f)),"cloud Activity lifecycle never releases game");
  first.changing=true;a.focused=false;app.callbacks.onActivityDestroyed(first);Handler.drain();ok(CloudPaths.claimed(lease(f)),"configuration destruction retains lease");
  MainActivity recreated=game(a);CloudHooks.requireGameLease(recreated);ok(CloudPaths.claimed(lease(f)),"tracked same-process configuration recreation allowed");
  app.callbacks.onActivityDestroyed(recreated);ended(a,f,"last actual game destruction");denied(game(a),"late game after destruction denied");
  a=launcher();f=flow(a,false);ready(f);denied(game(a),"unclaimed preflight lease denied");cancel.invoke(null,f);ended(a,f,"pending cancel");
  a=launcher();f=flow(a,true);ready(f);settle.invoke(null,f,1500L);Handler.drain();ended(a,f,"native no-op dispatch");denied(game(a),"late dispatch after cancellation denied");
  a=launcher();f=flow(a,true);ready(f);a.focused=false;settle.invoke(null,f,1500L);Handler.drain();ok(CloudPaths.claimed(lease(f)),"open native dialog does not time-release");a.focused=true;app.callbacks.onActivityResumed(a);Handler.drain();ended(a,f,"native dialog cancel focus return");
  a=launcher();f=flow(a,false);app.callbacks.onActivityDestroyed(a);ended(a,f,"launcher destroyed while preflight pending");
  a=launcher();f=flow(a,true);ready(f);MainActivity g=game(a);CloudHooks.requireGameLease(g);g.changing=true;app.callbacks.onActivityDestroyed(g);Handler.drain();ended(a,f,"abandoned recreation returns to focused launcher");denied(game(a),"late abandoned recreation denied");
  a=launcher();f=flow(a,true);ready(f);CloudPaths.endLaunch(lease(f));denied(game(a),"expired lock lease denied even if flow remains");cancel.invoke(null,f);
  System.out.println("HooksReviewTest: "+checks+" assertions PASS (fake Android; real Hooks/Paths; no device/network)");
 }
}''',
}
SRC.mkdir(parents=True,exist_ok=True);OUT.mkdir(parents=True,exist_ok=True)
for name,code in files.items():
 p=SRC/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(code,encoding='utf-8')
tools=ROOT.parent/'.tools';jdk=tools/'jdk-17.0.21.1+2/bin';android=tools/'android-sdk/platforms/android-35/android.jar'
production=[ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudHooks.java',ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudPaths.java']
commands=[[str(jdk/'javac.exe'),'-J-Duser.language=en','-encoding','UTF-8','-source','11','-target','11','-cp',str(android),'-d',str(OUT),*map(str,sorted(SRC.rglob('*.java'))+production)],[str(jdk/'java.exe'),'-cp',str(OUT),'com.sync.cinderbox.cloud.HooksReviewTest']]
logs=[]
for cmd in commands:
 r=subprocess.run(cmd,capture_output=True);output=r.stdout.decode('utf-8',errors='replace')+r.stderr.decode('utf-8',errors='replace');print(output);logs.append(output)
 if r.returncode:raise SystemExit(r.returncode)
(BASE/'result.json').write_text(json.dumps({'passed':True,'scope':'real CloudHooks and CloudPaths, fake Android; no device or network','output':logs},ensure_ascii=False,indent=2),encoding='utf-8')
