package com.sync.cinderbox.cloud;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.*;

/** Bound IPC remains available; only explicit login temporarily starts foreground work. */
public final class CloudService extends Service {
    private static final String PREPARE="com.sync.cinderbox.cloud.PREPARE_AUTH";
    private static final String CANCEL="com.sync.cinderbox.cloud.CANCEL_AUTH";
    static final String CHANNEL="cinderbox_steam_auth";
    private static final int NOTIFICATION_ID=47013;
    private final Handler main=new Handler(Looper.getMainLooper());
    private Messenger messenger;
    private CloudRuntime runtime;
    private CloudAuthKeepAlive keepAlive;
    private PowerManager.WakeLock wakeLock;
    private boolean startRequested,foreground;
    private long lastHandledPrepare;

    /** Call synchronously from the visible login button, before sending its IPC. No credentials. */
    public static long prepareAuthentication(Context context){
        long token=SystemClock.elapsedRealtimeNanos();
        context.startForegroundService(new Intent(context,CloudService.class).setAction(PREPARE).putExtra("authForegroundToken",token));return token;
    }
    @Override public void onCreate(){
        super.onCreate();runtime=CloudRuntime.get(this);
        keepAlive=new CloudAuthKeepAlive(new CloudAuthKeepAlive.Host(){
            public void start(){startProtection();}
            public void renew(){renewWakeLock();}
            public void stop(){stopProtection();}
            public void cancelAuthentication(){runtime.network.cancelPendingLogin();}
            public boolean authenticationBusy(){return runtime.network.isBusy();}
            public void post(Runnable task,long delay){main.postDelayed(task,delay);}
            public void remove(Runnable task){main.removeCallbacks(task);}
        });
        messenger=new Messenger(new Handler(Looper.getMainLooper(),m->{
            if(m.what==CloudIpc.REQUEST)handle(m.getData(),m.replyTo);return true;
        }));
    }
    private void handle(Bundle args,Messenger reply){
        updateProtectionDiagnostics();
        Bundle request=args==null?new Bundle():new Bundle(args);String op=request.getString("op","status");
        if(!"login".equals(op)&&!"qr".equals(op)){runtime.handle(request,reply);return;}
        CloudLoginDiagnostics.record(this,"AUTH_REQUESTED");
        CloudAuthKeepAlive.Request lease=null;
        try{
            long token=request.getLong("authForegroundToken",0);startRequested=token>0;lastHandledPrepare=Math.max(lastHandledPrepare,token);
            lease=keepAlive.begin();final CloudAuthKeepAlive.Request queued=lease;
            runtime.handle(request,reply,queued::active,queued::authenticate,()->main.post(queued::completed));
        }catch(RuntimeException error){
            if(lease!=null)lease.completed();
            Bundle result=runtime.status();result.putString("op",op);result.putString("status","ERROR");
            result.putString("message","无法启动 Steam 登录后台保护，请返回应用重试（"+error.getClass().getSimpleName()+"）");
            result.putLong("requestId",request.getLong("requestId",0));result.putString("platform",request.getString("platform","desktop"));result.putString("farm",request.getString("farm",""));
            CloudIpc.send(reply,CloudIpc.RESPONSE,result);
        }
    }
    private void startProtection(){
        try{
            if(!startRequested){long token=SystemClock.elapsedRealtimeNanos();lastHandledPrepare=Math.max(lastHandledPrepare,token);startForegroundService(new Intent(this,CloudService.class).setAction(PREPARE).putExtra("authForegroundToken",token));startRequested=true;}
            NotificationManager notifications=(NotificationManager)getSystemService(Context.NOTIFICATION_SERVICE);
            if(notifications==null)throw new IllegalStateException("Notification manager unavailable");
            notifications.createNotificationChannel(new NotificationChannel(CHANNEL,"Steam 登录",NotificationManager.IMPORTANCE_LOW));
            Intent open=new Intent().setClassName(getPackageName(),"com.game.cinderbox.launcher.LauncherActivity").addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP|Intent.FLAG_ACTIVITY_CLEAR_TOP);
            PendingIntent content=PendingIntent.getActivity(this,NOTIFICATION_ID,open,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
            PendingIntent cancel=PendingIntent.getService(this,NOTIFICATION_ID,new Intent(this,CloudService.class).setAction(CANCEL),PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
            Notification.Builder builder=new Notification.Builder(this,CHANNEL).setSmallIcon(android.R.drawable.stat_sys_upload)
                .setContentTitle("Steam 登录正在进行").setContentText("可切换到 Steam 应用批准；完成或取消后自动结束")
                .setCategory(Notification.CATEGORY_SERVICE).setOngoing(true).setOnlyAlertOnce(true).setContentIntent(content)
                .addAction(new Notification.Action.Builder(android.R.drawable.ic_menu_close_clear_cancel,"取消登录",cancel).build());
            if(Build.VERSION.SDK_INT>=31)builder.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE);
            if(Build.VERSION.SDK_INT>=29)startForeground(NOTIFICATION_ID,builder.build(),ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
            else startForeground(NOTIFICATION_ID,builder.build());
            foreground=true;renewWakeLock();CloudLoginDiagnostics.record(this,"PROTECTION_STARTED");
        }catch(RuntimeException error){CloudLoginDiagnostics.record(this,"PROTECTION_START_FAILED");stopProtection();throw error;}
    }
    private void renewWakeLock(){
        if(wakeLock==null){PowerManager power=(PowerManager)getSystemService(Context.POWER_SERVICE);if(power==null)throw new IllegalStateException("Power manager unavailable");wakeLock=power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,getPackageName()+":steam-auth");wakeLock.setReferenceCounted(false);}
        if(wakeLock.isHeld())wakeLock.release();wakeLock.acquire(CloudAuthKeepAlive.AUTH_TIMEOUT_MS+1000L);updateProtectionDiagnostics();
    }
    private void stopProtection(){
        boolean hadResources=foreground||wakeLock!=null;
        try{if(wakeLock!=null&&wakeLock.isHeld())wakeLock.release();}catch(RuntimeException ignored){}finally{wakeLock=null;}
        try{if(foreground)stopForeground(STOP_FOREGROUND_REMOVE);}catch(RuntimeException ignored){}finally{foreground=false;}
        updateProtectionDiagnostics();if(hadResources)CloudLoginDiagnostics.record(this,"PROTECTION_RELEASED");
        startRequested=false;stopSelf();
    }
    private void updateProtectionDiagnostics(){
        boolean held=false;try{held=wakeLock!=null&&wakeLock.isHeld();}catch(RuntimeException ignored){}
        CloudLoginDiagnostics.setProtection(foreground,held);
    }
    @Override public int onStartCommand(Intent intent,int flags,int startId){
        String action=intent==null?"":intent.getAction();
        if(CANCEL.equals(action)){CloudLoginDiagnostics.record(this,"AUTH_CANCELLED");keepAlive.cancel();stopSelf(startId);}
        else if(PREPARE.equals(action)){
            CloudLoginDiagnostics.record(this,"AUTH_PREPARE");
            long token=intent.getLongExtra("authForegroundToken",0);
            if(token>0&&token<=lastHandledPrepare){if(!keepAlive.active())stopSelf(startId);}
            else{lastHandledPrepare=Math.max(lastHandledPrepare,token);startRequested=true;try{keepAlive.prepare();}catch(RuntimeException ignored){stopSelf(startId);}}
        }
        else stopSelf(startId);
        return START_NOT_STICKY;
    }
    @Override public IBinder onBind(Intent intent){return messenger.getBinder();}
    @Override public void onTimeout(int startId,int foregroundServiceType){CloudLoginDiagnostics.record(this,"AUTH_TIMEOUT");keepAlive.cancel();stopSelf(startId);}
    @Override public void onDestroy(){CloudLoginDiagnostics.record(this,"SERVICE_DESTROYED");try{if(keepAlive!=null)keepAlive.cancel();}finally{stopProtection();super.onDestroy();}}
}
