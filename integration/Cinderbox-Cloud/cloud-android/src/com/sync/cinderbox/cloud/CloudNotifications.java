package com.sync.cinderbox.cloud;

import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;

/** Notification preferences only; never starts or resumes authentication. */
final class CloudNotifications {
    static final String PERMISSION="android.permission.POST_NOTIFICATIONS";
    static final int REQUEST_CODE=47014;
    static final int ENABLED=0,PERMISSION_OFF=1,APP_OFF=2,CHANNEL_OFF=3,UNKNOWN=4;
    private static final String PREFERENCES="cinderbox_login_notifications",REQUESTED="permission_requested";

    private CloudNotifications() {}

    static int state(Context context){
        if(context==null)return UNKNOWN;
        try{
            if(Build.VERSION.SDK_INT>=33&&context.checkSelfPermission(PERMISSION)!=PackageManager.PERMISSION_GRANTED)return PERMISSION_OFF;
            NotificationManager manager=(NotificationManager)context.getSystemService(Context.NOTIFICATION_SERVICE);
            if(manager==null)return UNKNOWN;
            if(!manager.areNotificationsEnabled())return APP_OFF;
            NotificationChannel channel=Build.VERSION.SDK_INT>=26?manager.getNotificationChannel(CloudService.CHANNEL):null;
            return channel!=null&&channel.getImportance()==NotificationManager.IMPORTANCE_NONE?CHANNEL_OFF:ENABLED;
        }catch(RuntimeException ignored){return UNKNOWN;}
    }

    static String description(int state){
        if(state==ENABLED)return "已开启：登录时可在通知栏查看进度和取消登录。";
        if(state==CHANNEL_OFF)return "登录通知已关闭，请在系统设置中开启“Steam 登录”。仍可继续登录。";
        if(state==PERMISSION_OFF||state==APP_OFF)return "尚未开启。仍可继续登录，但通知栏不会显示登录进度。";
        return "暂时无法读取通知状态，可到系统设置查看。";
    }

    static String actionTitle(int state){return state==PERMISSION_OFF||state==APP_OFF||state==CHANNEL_OFF?"开启登录通知":"通知设置";}

    static boolean canRequestPermission(Context context,boolean showRationale){
        if(context==null||Build.VERSION.SDK_INT<33)return false;
        try{return context.checkSelfPermission(PERMISSION)!=PackageManager.PERMISSION_GRANTED
                &&(showRationale||!context.getSharedPreferences(PREFERENCES,Context.MODE_PRIVATE).getBoolean(REQUESTED,false));}
        catch(RuntimeException ignored){return false;}
    }

    /** Only a nonsecret attempt flag is saved, so a fixed denial leads to settings. */
    static boolean markPermissionRequested(Context context){
        if(context==null)return false;
        try{context.getSharedPreferences(PREFERENCES,Context.MODE_PRIVATE).edit().putBoolean(REQUESTED,true).apply();return true;}
        catch(RuntimeException ignored){return false;}
    }

    static boolean openSettings(Context context){
        if(context==null)return false;
        if(Build.VERSION.SDK_INT>=26){
            if(state(context)==CHANNEL_OFF&&launch(context,new Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS)
                    .putExtra(Settings.EXTRA_APP_PACKAGE,context.getPackageName()).putExtra(Settings.EXTRA_CHANNEL_ID,CloudService.CHANNEL)))return true;
            if(launch(context,new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE,context.getPackageName())))return true;
        }
        return launch(context,new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,Uri.parse("package:"+context.getPackageName())));
    }

    private static boolean launch(Context context,Intent intent){
        try{context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));return true;}
        catch(RuntimeException ignored){return false;}
    }
}
