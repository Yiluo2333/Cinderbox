package com.sync.cinderbox.cloud;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.PowerManager;
import android.provider.Settings;
import java.util.Locale;

/** Explicit help/settings/copy actions only. Never changes power settings or starts a login. */
final class CloudBackgroundLogin {
    private CloudBackgroundLogin() {}

    static String advice(){
        String maker=Build.MANUFACTURER==null?"":Build.MANUFACTURER.toLowerCase(Locale.ROOT);
        boolean xiaomi=maker.contains("xiaomi")||maker.contains("redmi")||maker.contains("poco");
        return "通知已开启，也可能仍被手机限制后台联网。\n\n"
            +(xiaomi?"小米／Redmi：在本应用的系统设置里找到“省电策略”或“电池”，尝试设为“无限制”。不同系统版本的名称可能不同。":"在本应用的系统设置里找到“电池”或“后台运行”，尝试允许后台运行。")
            +"\n\n如果已允许后台运行（例如已设为“无限制”）仍然中断，无需反复修改同一设置，可直接复制诊断。去 Steam 批准后，请返回本应用等待完成。连接暂时中断时，会在本次登录的有效期内尝试继续验证。\n\n如果仍然失败，可复制登录诊断发给开发者。诊断只含设备、后台保护和登录阶段，不含账号、密码、验证码或令牌。";
    }

    static boolean openSettings(Context context){
        if(context==null)return false;
        try{context.startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,Uri.parse("package:"+context.getPackageName())).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));return true;}
        catch(RuntimeException ignored){return false;}
    }

    static String deviceReport(Context context){
        String optimization="无法读取",version="未知";
        if(context!=null)try{PowerManager power=(PowerManager)context.getSystemService(Context.POWER_SERVICE);if(power!=null)optimization=power.isIgnoringBatteryOptimizations(context.getPackageName())?"已豁免":"未豁免";}catch(RuntimeException ignored){}
        if(context!=null)try{version=context.getPackageManager().getPackageInfo(context.getPackageName(),0).versionName;}catch(Exception ignored){}
        return "Cinderbox 登录诊断\n版本："+version+"\n设备："+Build.MANUFACTURER+" "+Build.MODEL+"\nAndroid："+Build.VERSION.RELEASE+" / API "+Build.VERSION.SDK_INT
            +"\n系统电池优化："+optimization+"（不代表厂商省电策略的状态）";
    }

    static boolean copyDiagnostics(Context context,String report){
        if(context==null||report==null||report.isEmpty())return false;
        try{ClipboardManager clipboard=(ClipboardManager)context.getSystemService(Context.CLIPBOARD_SERVICE);if(clipboard==null)return false;
            clipboard.setPrimaryClip(ClipData.newPlainText("Cinderbox 登录诊断",deviceReport(context)+"\n\n"+report));return true;
        }catch(RuntimeException ignored){return false;}
    }
}
