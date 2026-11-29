package com.sync.cinderbox.cloud;

import android.app.*;
import android.content.*;
import android.os.*;
import android.view.*;
import android.widget.*;
import java.lang.ref.WeakReference;
import java.util.*;

/** Narrow host hooks; the original Mono Activity initialization remains authoritative. */
public final class CloudHooks {
    private static final int PLAY=0x7f0801ec,SETTINGS=0x7f080101;
    private static final String LAUNCHER="com.game.cinderbox.launcher.LauncherActivity",GAME="crc6457ada2a4a424b996.MainActivity";
    private static final WeakHashMap<Activity,Boolean> installed=new WeakHashMap<>();
    private static final Set<View> bypass=Collections.newSetFromMap(new WeakHashMap<View,Boolean>());
    private static final Handler main=new Handler(Looper.getMainLooper());
    private static boolean callbacksInstalled;
    private static Flow current;
    private static final class Flow {
        final WeakReference<Activity> launcher;final WeakReference<View> play;final String platform;final CloudPaths.LaunchLease lease;
        final Set<Activity> games=Collections.newSetFromMap(new WeakHashMap<Activity,Boolean>());
        ServiceConnection connection;Context serviceContext;Runnable timeout,settle;
        boolean bound,preflightDone,preflightPassed,nativeRequested,nativeReturned,gameSeen,recreating,closed;
        Flow(Activity a,View v,String p,CloudPaths.LaunchLease l){launcher=new WeakReference<>(a);play=new WeakReference<>(v);platform=p;lease=l;}
    }
    public static void install(Activity a){install(a,null);}
    public static void install(Activity a,Bundle saved){
        if(!isLauncher(a)||installed.containsKey(a))return;installed.put(a,true);
        installCallbacks(a.getApplication());
        final Context app=a.getApplicationContext();
        new Thread(()->{try{CloudPaths.refreshBridgeBranding(app);}catch(Exception ignored){/* Retry through the existing verified deployment on the next game launch. */}},"cinderbox-bridge-branding").start();
        final WeakReference<Activity> weak=new WeakReference<>(a);
        CloudNavigation.install(a,saved);
        a.getWindow().getDecorView().getViewTreeObserver().addOnWindowFocusChangeListener(focused->{
            Flow f=current;if(focused&&f!=null&&f.launcher.get()==weak.get())settleNative(f,750);
        });
    }
    private static void installCallbacks(Application app){
        if(callbacksInstalled)return;callbacksInstalled=true;
        app.registerActivityLifecycleCallbacks(new Application.ActivityLifecycleCallbacks(){
            public void onActivityCreated(Activity a,Bundle state){}
            public void onActivityStarted(Activity a){}
            public void onActivityResumed(Activity a){Flow f=current;if(f!=null&&f.launcher.get()==a)settleNative(f,750);}
            public void onActivityPaused(Activity a){}
            public void onActivityStopped(Activity a){}
            public void onActivitySaveInstanceState(Activity a,Bundle state){}
            public void onActivityDestroyed(Activity a){
                CloudNavigation.destroy(a);
                Flow f=current;if(f==null)return;
                if(f.games.remove(a)){
                    if(a.isChangingConfigurations()){f.recreating=true;settleNative(f,1500);return;}
                    if(f.games.isEmpty())cancel(f);
                }else if(f.launcher.get()==a&&!f.gameSeen)cancel(f);
            }
        });
    }
    /** Injected immediately before MainActivity's original native onCreate call. */
    public static void requireGameLease(Activity a){
        Flow f=current;
        if(Looper.myLooper()!=Looper.getMainLooper()||!isGame(a)||f==null||f.closed||!f.preflightPassed||!f.nativeRequested||!CloudPaths.claimed(f.lease))
            throw new IllegalStateException("游戏启动保护：当前启动未通过云存档检查，请从桌面启动器重新进入。");
        if(f.games.contains(a))return;
        if(f.gameSeen&&(!f.recreating||!f.games.isEmpty()))
            throw new IllegalStateException("游戏启动保护：已有游戏实例，请返回启动器重新进入。");
        f.games.add(a);f.gameSeen=true;f.recreating=false;
        if(f.settle!=null){main.removeCallbacks(f.settle);f.settle=null;}
    }
    public static boolean intercept(Object listener,View v){
        Activity a=activity(v.getContext());
        if(!isLauncher(a)||v.getId()!=PLAY)return false;
        synchronized(bypass){if(bypass.remove(v))return false;}
        if(current!=null)return true;
        Flow f=null;
        try{
            String platform=CloudPaths.active(a);CloudPaths.platform(platform);
            f=new Flow(a,v,platform,CloudPaths.beginLaunch(a));current=f;v.setEnabled(false);
            CloudPaths.installBridge(a,f.lease);CloudPaths.preparePreflight(f.lease);preflight(f);
        }catch(Exception e){if(f!=null)cancel(f);else v.setEnabled(true);error(a,"云存档启动保护",e.getMessage());}
        return true;
    }
    static Activity activity(Context c){for(int i=0;i<12&&c instanceof ContextWrapper;i++){if(c instanceof Activity)return(Activity)c;Context n=((ContextWrapper)c).getBaseContext();if(n==c)break;c=n;}return null;}
    private static void preflight(Flow f){
        Activity a=f.launcher.get();if(!alive(a)){cancel(f);return;}
        f.serviceContext=a.getApplicationContext();
        Messenger reply=new Messenger(new Handler(Looper.getMainLooper(),m->{if(m.what==CloudIpc.RESPONSE)finishPreflight(f,m.getData());return true;}));
        f.connection=new ServiceConnection(){
            public void onServiceConnected(ComponentName name,IBinder binder){
                if(f.closed||f.preflightDone)return;
                try{Bundle b=new Bundle();b.putString("platform",f.platform);b.putString("launchTicket",f.lease.ticket);new Messenger(binder).send(CloudIpc.request("preflight",b,reply));}
                catch(Exception e){finishPreflight(f,CloudIpc.result("preflight","ERROR",e.getMessage()));}
            }
            public void onServiceDisconnected(ComponentName name){finishPreflight(f,CloudIpc.result("preflight","ERROR","云进程已断开"));}
            public void onBindingDied(ComponentName name){finishPreflight(f,CloudIpc.result("preflight","ERROR","云进程绑定已失效"));}
            public void onNullBinding(ComponentName name){finishPreflight(f,CloudIpc.result("preflight","ERROR","云进程不可用"));}
        };
        f.timeout=()->finishPreflight(f,CloudIpc.result("preflight","ERROR","云检查仍在进行，请在云存档页面查看状态；本次未进入游戏。"));
        main.postDelayed(f.timeout,120000);
        f.bound=f.serviceContext.bindService(new Intent(f.serviceContext,CloudService.class),f.connection,Context.BIND_AUTO_CREATE);
        if(!f.bound)finishPreflight(f,CloudIpc.result("preflight","ERROR","无法启动云进程"));
    }
    private static void finishPreflight(Flow f,Bundle b){
        if(f.closed||f.preflightDone)return;f.preflightDone=true;disconnect(f);
        Activity a=f.launcher.get();if(!alive(a)){cancel(f);return;}
        String status=b.getString("status","ERROR"),message=b.getString("message","同步检查失败");
        if("OK".equals(status)){f.preflightPassed=true;launch(f);return;}
        if("OFFLINE".equals(status)){
            f.preflightPassed=true;
            new AlertDialog.Builder(a).setTitle("离线游玩").setMessage(message+"\n可以离线进入；正式保存会保留为待同步任务。")
                .setNegativeButton("取消",(d,w)->cancel(f)).setPositiveButton("离线继续",(d,w)->launch(f)).setOnCancelListener(d->cancel(f)).show();
        }else{
            cancel(f);
            new AlertDialog.Builder(a).setTitle("需要处理云存档").setMessage(message).setNegativeButton("取消",null)
                .setPositiveButton("打开云存档",(d,w)->openCloud(a)).show();
        }
    }
    private static void launch(Flow f){
        Activity a=f.launcher.get();View v=f.play.get();if(f.closed||!alive(a)||v==null){cancel(f);return;}
        try{
            if(!f.platform.equals(CloudPaths.active(a)))throw new java.io.IOException("游戏平台已改变，请重新点击游玩");
            CloudPaths.claimLaunch(f.lease);f.nativeRequested=true;v.setEnabled(true);
            synchronized(bypass){bypass.add(v);}
            boolean clicked;try{clicked=v.performClick();}finally{synchronized(bypass){bypass.remove(v);}f.nativeReturned=true;}
            if(!clicked){cancel(f);return;}settleNative(f,1500);
        }catch(Exception e){cancel(f);error(a,"游戏启动保护",e.getMessage());}
    }
    private static void settleNative(Flow f,long delay){
        if(f.closed||!f.nativeRequested||!f.nativeReturned||(f.gameSeen&&(!f.recreating||!f.games.isEmpty())))return;
        if(f.settle!=null)main.removeCallbacks(f.settle);
        f.settle=()->{f.settle=null;Activity a=f.launcher.get();if(!f.closed&&(!f.gameSeen||(f.recreating&&f.games.isEmpty()))&&alive(a)&&a.hasWindowFocus())cancel(f);};
        main.postDelayed(f.settle,delay);
    }
    private static void disconnect(Flow f){
        if(f.timeout!=null){main.removeCallbacks(f.timeout);f.timeout=null;}
        if(f.bound&&f.connection!=null&&f.serviceContext!=null){try{f.serviceContext.unbindService(f.connection);}catch(IllegalArgumentException ignored){}f.bound=false;}
        f.connection=null;f.serviceContext=null;
    }
    private static void cancel(Flow f){
        if(f==null||f.closed)return;f.closed=true;disconnect(f);
        if(f.settle!=null){main.removeCallbacks(f.settle);f.settle=null;}
        View v=f.play.get();if(v!=null){synchronized(bypass){bypass.remove(v);}v.setEnabled(true);}
        CloudPaths.endLaunch(f.lease);if(current==f)current=null;
    }
    private static boolean alive(Activity a){return a!=null&&!a.isFinishing()&&!a.isDestroyed();}
    private static boolean isLauncher(Activity a){return a!=null&&"com.sync.cinderbox".equals(a.getPackageName())&&LAUNCHER.equals(a.getClass().getName());}
    private static boolean isGame(Activity a){return a!=null&&"com.sync.cinderbox".equals(a.getPackageName())&&GAME.equals(a.getClass().getName());}
    private static void openCloud(Activity a){if(alive(a))CloudNavigation.open(a);}
    private static void error(Activity a,String title,String message){if(alive(a))new AlertDialog.Builder(a).setTitle(title).setMessage(message==null?"操作未完成，请重试":message).setPositiveButton("确定",null).show();}
}
