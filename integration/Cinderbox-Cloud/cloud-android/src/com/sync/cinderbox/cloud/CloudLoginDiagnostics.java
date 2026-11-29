package com.sync.cinderbox.cloud;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Process;
import android.os.SystemClock;
import java.util.ArrayDeque;

/** Bounded, app-private login lifecycle codes. Never accepts arbitrary diagnostic text. */
final class CloudLoginDiagnostics {
    private static final String PREFERENCES="cloud-login-diagnostics",KEY="history";
    private static final int LIMIT=32,MAX_STORED_CHARACTERS=8192;
    private static final ArrayDeque<Entry> entries=new ArrayDeque<>();
    private static boolean loaded,processStarted,foreground,wakeLock,storageAvailable=true;
    private static long protectionCheckedAt=-1;
    private CloudLoginDiagnostics() {}

    static synchronized void started(Context context){
        if(context==null||processStarted)return;
        load(context);processStarted=true;append("PROCESS_STARTED");persist(context);
    }

    /** Unknown codes are rejected without persisting or reporting their contents. */
    static synchronized void record(Context context,String event){
        if(label(event)==null||context==null)return;
        started(context);
        if("PROCESS_STARTED".equals(event))return;
        Entry last=entries.peekLast();if(last!=null&&last.event.equals(event))return;
        append(event);persist(context);
    }

    /** Called only by the cloud Service after checking its actual Android resources. */
    static synchronized void setProtection(boolean foregroundActive,boolean wakeLockHeld){
        foreground=foregroundActive;wakeLock=wakeLockHeld;protectionCheckedAt=SystemClock.elapsedRealtime();
    }

    static synchronized String report(Context context){
        started(context);long now=SystemClock.elapsedRealtime();
        StringBuilder out=new StringBuilder("Steam 登录诊断（不含账号或存档内容）\n");
        out.append("当前云进程：").append(Process.myPid()).append('\n');
        if(protectionCheckedAt<0)out.append("登录后台保护：本进程尚未检查\n");
        else{
            out.append("登录通知服务：").append(foreground?"运行中":"未运行").append('\n');
            out.append("CPU 保活：").append(wakeLock?"已持有":"未持有").append('\n');
            out.append("以上资源状态检查于 ").append(Math.max(0,now-protectionCheckedAt)).append(" 毫秒前\n");
        }
        out.append("最近登录记录（最多 32 条；时间为开机后的秒数）\n");
        Entry lastStart=null;for(Entry entry:entries)if("PROCESS_STARTED".equals(entry.event))lastStart=entry;
        for(Entry entry:entries){
            if("PROCESS_STARTED".equals(entry.event)){
                out.append(entry==lastStart?"—— 本次云进程启动 ——\n":"—— 较早云进程启动 ——\n");
            }
            out.append(entry.elapsed/1000).append('.').append((entry.elapsed%1000)/100).append(" 秒 · ").append(label(entry.event)).append(" [").append(entry.event).append("]\n");
        }
        if(!storageAvailable)out.append("部分记录暂时无法保存；当前内存记录仍可查看。\n");
        return out.toString().trim();
    }

    private static void append(String event){
        while(entries.size()>=LIMIT)entries.removeFirst();entries.addLast(new Entry(SystemClock.elapsedRealtime(),event));
    }
    private static void load(Context context){
        if(loaded)return;loaded=true;
        try{
            String stored=context.getSharedPreferences(PREFERENCES,Context.MODE_PRIVATE).getString(KEY,"");
            if(stored==null)return;
            if(stored.length()>MAX_STORED_CHARACTERS)stored=stored.substring(stored.length()-MAX_STORED_CHARACTERS);
            for(String line:stored.split("\n")){
                int delimiter=line.indexOf('|');if(delimiter<1||delimiter>19)continue;
                String event=line.substring(delimiter+1);if(label(event)==null)continue;
                String value=line.substring(0,delimiter);boolean digits=true;for(int i=0;i<value.length();i++)if(value.charAt(i)<'0'||value.charAt(i)>'9'){digits=false;break;}
                if(!digits)continue;
                try{long elapsed=Long.parseLong(value);while(entries.size()>=LIMIT)entries.removeFirst();entries.addLast(new Entry(elapsed,event));}catch(NumberFormatException ignored){}
            }
        }catch(RuntimeException ignored){storageAvailable=false;}
    }
    private static void persist(Context context){
        try{
            StringBuilder stored=new StringBuilder();for(Entry entry:entries)stored.append(entry.elapsed).append('|').append(entry.event).append('\n');
            SharedPreferences preferences=context.getSharedPreferences(PREFERENCES,Context.MODE_PRIVATE);
            // Never block startForeground or authentication callbacks on a disk flush.
            // Android applies this bounded value in memory and queues its private write.
            preferences.edit().putString(KEY,stored.toString()).apply();storageAvailable=true;
        }catch(RuntimeException ignored){storageAvailable=false;}
    }
    private static String label(String event){
        if(event==null)return null;
        switch(event){
            case "PROCESS_STARTED":return "云进程已启动";
            case "AUTH_PREPARE":return "收到登录后台保护请求";
            case "AUTH_REQUESTED":return "收到登录操作";
            case "PROTECTION_STARTED":return "登录后台保护已启动";
            case "PROTECTION_START_FAILED":return "登录后台保护启动失败";
            case "PROTECTION_RELEASED":return "登录后台保护已结束";
            case "AUTH_CANCELLED":return "用户取消登录";
            case "AUTH_TIMEOUT":return "系统结束登录后台保护";
            case "SERVICE_DESTROYED":return "登录服务已销毁";
            case "AUTH_CONNECTING":return "正在连接或恢复 Steam";
            case "AUTH_AUTHENTICATING":return "正在验证 Steam 登录";
            case "AUTH_WAITING_GUARD":return "等待 Steam 确认或验证码";
            case "AUTH_WAITING_QR":return "等待扫描 Steam 二维码";
            case "AUTH_LOGGING_IN":return "正在完成 Steam 登录";
            case "AUTH_LOGGED_IN":return "Steam 登录已成功";
            case "AUTH_IDLE":return "当前没有进行中的登录";
            case "AUTH_ERROR":return "Steam 登录出现错误";
            default:return null;
        }
    }
    private static final class Entry {final long elapsed;final String event;Entry(long time,String code){elapsed=time;event=code;}}
}
