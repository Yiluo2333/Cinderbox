package com.sync.cinderbox.cloud;

import android.content.*;
import org.json.*;
import java.io.*;
import java.nio.channels.*;
import java.nio.file.*;
import java.security.*;
import java.util.*;

final class CloudPaths {
    static File platform(String p)throws IOException {
        if(!"desktop".equals(p)&&!"mobile".equals(p))throw new IOException("未知游戏平台");
        return new File(android.os.Environment.getExternalStorageDirectory(),"StardewValley/"+p);
    }
    static String active(Context c) {return c.getSharedPreferences("cinderbox_launcher",0).getString("active_platform","desktop");}
    static File saves(String p)throws IOException {File f=new File(platform(p),"SavesCloud");Files.createDirectories(f.toPath());return f;}
    static File state(Context c) {File f=new File(c.getFilesDir(),"cloud-state");f.mkdirs();return f;}
    static FileLock lock(Context c)throws IOException {
        FileLock gate=fileLock(new File(state(c),"launch.lock"));if(gate==null)return null;
        try{return fileLock(new File(state(c),"game.lock"));}finally{unlock(gate);}
    }
    private static FileLock fileLock(File f)throws IOException {
        FileChannel ch=FileChannel.open(f.toPath(),StandardOpenOption.CREATE,StandardOpenOption.WRITE);
        try {FileLock lock=ch.tryLock();if(lock==null)ch.close();return lock;}
        catch(OverlappingFileLockException e){ch.close();return null;}
        catch(IOException|RuntimeException e){ch.close();throw e;}
    }
    /** Held by the host from bridge deployment through preflight and native game lifetime. */
    static final class LaunchLease {
        final String ticket;final File ticketFile;final FileLock gate;FileLock game;boolean closed;
        LaunchLease(String t,File f,FileLock g,FileLock l){ticket=t;ticketFile=f;gate=g;game=l;}
    }
    static LaunchLease beginLaunch(Context c)throws Exception {
        File root=state(c);FileLock gate=fileLock(new File(root,"launch.lock"));if(gate==null)throw new IOException("已有启动检查或游戏正在进行");
        FileLock game=null;
        try{game=fileLock(new File(root,"game.lock"));if(game==null)throw new IOException("存档事务正在进行，请稍后启动");
            String token=UUID.randomUUID().toString();File ticket=new File(root,"launch.ticket");atomic(ticket,token.getBytes(java.nio.charset.StandardCharsets.US_ASCII));
            return new LaunchLease(token,ticket,gate,game);
        }catch(Exception e){unlock(game);unlock(gate);throw e;}
    }
    static void preparePreflight(LaunchLease lease)throws IOException {
        synchronized(lease){requireLease(lease);unlock(lease.game);lease.game=null;}
    }
    static FileLock preflightLock(Context c,String ticket)throws IOException {
        if(ticket==null||ticket.isEmpty())return lock(c);
        if(!ticket.matches("[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}"))throw new IOException("启动检查凭据非法");
        File root=state(c);validateTicket(root,ticket);FileLock game=fileLock(new File(root,"game.lock"));
        if(game==null)return null;
        try{validateTicket(root,ticket);return game;}catch(IOException|RuntimeException e){unlock(game);throw e;}
    }
    private static void validateTicket(File root,String ticket)throws IOException {
        FileLock test=fileLock(new File(root,"launch.lock"));
        if(test!=null){unlock(test);throw new IOException("启动检查已取消，请重新点击游玩");}
        File tokenFile=new File(root,"launch.ticket");if(!tokenFile.isFile()||tokenFile.length()!=36)throw new IOException("启动检查凭据已失效");
        String expected=new String(Files.readAllBytes(tokenFile.toPath()),java.nio.charset.StandardCharsets.US_ASCII);
        if(!MessageDigest.isEqual(ticket.getBytes(java.nio.charset.StandardCharsets.US_ASCII),expected.getBytes(java.nio.charset.StandardCharsets.US_ASCII)))throw new IOException("启动检查凭据已变化");
    }
    static void claimLaunch(LaunchLease lease)throws IOException {
        synchronized(lease){requireLease(lease);if(lease.game!=null&&lease.game.isValid())return;
            lease.game=fileLock(new File(lease.ticketFile.getParentFile(),"game.lock"));if(lease.game==null)throw new IOException("启动检查尚未结束，请稍后重试");}
    }
    private static void requireLease(LaunchLease lease)throws IOException {
        if(lease==null||lease.closed||!lease.gate.isValid())throw new IOException("启动检查已取消，请重新点击游玩");
    }
    static boolean claimed(LaunchLease lease){
        if(lease==null)return false;synchronized(lease){return !lease.closed&&lease.gate.isValid()&&lease.game!=null&&lease.game.isValid();}
    }
    static void endLaunch(LaunchLease lease){
        if(lease==null)return;synchronized(lease){if(lease.closed)return;lease.closed=true;
            try{if(lease.ticketFile.isFile()&&lease.ticketFile.length()==36&&lease.ticket.equals(new String(Files.readAllBytes(lease.ticketFile.toPath()),java.nio.charset.StandardCharsets.US_ASCII)))Files.deleteIfExists(lease.ticketFile.toPath());}catch(IOException ignored){}
            unlock(lease.game);lease.game=null;unlock(lease.gate);}
    }
    static void unlock(FileLock l){if(l==null)return;FileChannel c=l.channel();try{l.release();}catch(IOException ignored){}finally{try{c.close();}catch(IOException ignored){}}}
    static boolean gameRunning(Context c)throws IOException {FileLock l=lock(c);if(l==null)return true;unlock(l);return false;}
    static String hash(File file)throws Exception {
        MessageDigest md=MessageDigest.getInstance("SHA-256");
        try(InputStream in=new FileInputStream(file)){byte[] b=new byte[65536];int n;while((n=in.read(b))!=-1)md.update(b,0,n);}
        StringBuilder s=new StringBuilder();for(byte b:md.digest())s.append(String.format(Locale.ROOT,"%02x",b&255));return s.toString();
    }
    static void atomic(File f,byte[] data)throws IOException {
        Files.createDirectories(f.getParentFile().toPath()); File t=new File(f.getParentFile(),f.getName()+".tmp-"+UUID.randomUUID());
        try(FileOutputStream out=new FileOutputStream(t)){out.write(data);out.getFD().sync();}
        try{Files.move(t.toPath(),f.toPath(),StandardCopyOption.ATOMIC_MOVE,StandardCopyOption.REPLACE_EXISTING);}catch(Exception e){t.delete();throw new IOException("无法原子发布 "+f.getName(),e);}
    }
    static JSONObject read(File f)throws Exception {
        if(f.length()>1024*1024)throw new IOException("元数据过大");
        return new JSONObject(new String(Files.readAllBytes(f.toPath()),java.nio.charset.StandardCharsets.UTF_8));
    }
    static void context(Context c,String p)throws Exception {
        android.content.SharedPreferences prefs=c.getSharedPreferences("cloud-binding",0);
        String id=prefs.getString("steamId","unbound"),owner=prefs.getString("liveOwner-"+p,"unbound");
        if(id==null||!id.matches("[1-9][0-9]{0,19}")||!id.equals(owner))id="unbound";
        JSONObject o=new JSONObject();o.put("schemaVersion",1);o.put("steamId",id);o.put("bindingGeneration",prefs.getLong("generation",0));
        atomic(new File(platform(p),"CloudContext.json"),o.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8));
    }
    static void installBridge(Context c,LaunchLease lease)throws Exception {
        synchronized(lease){requireLease(lease);if(lease.game==null||!lease.game.isValid())throw new IOException("部署桥接文件必须持有存档锁");}
        if(!"com.sync.cinderbox".equals(c.getPackageName()))throw new IOException("应用身份错误");
        JSONObject index;try(InputStream in=c.getAssets().open("cloud-bridge/index.json")){ByteArrayOutputStream b=new ByteArrayOutputStream();byte[] a=new byte[8192];int n;while((n=in.read(a))!=-1)b.write(a,0,n);index=new JSONObject(b.toString("UTF-8"));}
        JSONArray files=index.getJSONArray("files");
        for(String p:new String[]{"desktop","mobile"}) {
            File base=new File(platform(p),"Mods/Cinderbox.CloudBridge");if(Files.isSymbolicLink(base.toPath()))throw new IOException("桥接目录不能是符号链接");Files.createDirectories(base.toPath());
            for(int i=0;i<files.length();i++){JSONObject item=files.getJSONObject(i);String name=item.getString("name");if(!name.matches("[A-Za-z0-9][A-Za-z0-9_.-]*"))throw new IOException("桥接文件名非法");
                File f=new File(base,name);String expected=item.getString("sha256");if(!expected.matches("[0-9a-f]{64}")||Files.isSymbolicLink(f.toPath()))throw new IOException("桥接文件校验项非法");
                if(!f.isFile()||!hash(f).equals(expected)){try(InputStream in=c.getAssets().open("cloud-bridge/"+name)){ByteArrayOutputStream b=new ByteArrayOutputStream();byte[] a=new byte[65536];int n;while((n=in.read(a))!=-1){if(b.size()+n>32*1024*1024)throw new IOException("桥接文件过大");b.write(a,0,n);}byte[] bytes=b.toByteArray();StringBuilder digest=new StringBuilder();for(byte value:MessageDigest.getInstance("SHA-256").digest(bytes))digest.append(String.format(Locale.ROOT,"%02x",value&255));if(!expected.equals(digest.toString()))throw new IOException("桥接资源校验失败");atomic(f,bytes);}}
                if(!hash(f).equals(expected))throw new IOException("桥接校验失败");
            }
            saves(p);
        }
    }
    static void importOriginal(String p)throws Exception {
        File src=new File(platform(p),"Saves"),dst=saves(p);
        if(!src.isDirectory())return;
        File marker=new File(dst,".cinderbox-import-complete");if(marker.exists())return;
        File[] farms=src.listFiles(File::isDirectory);if(farms!=null)for(File farm:farms){
            if(!CloudRuntime.safe(farm.getName()))continue;
            File target=new File(dst,farm.getName());if(target.exists())continue;
            File staging=new File(dst,".import-"+UUID.randomUUID());Files.createDirectory(staging.toPath());
            try{for(String name:new String[]{farm.getName(),"SaveGameInfo",farm.getName()+"_old","SaveGameInfo_old"}){File f=new File(farm,name);if(f.isFile())Files.copy(f.toPath(),new File(staging,name).toPath());}
                if(!new File(staging,farm.getName()).isFile()||!new File(staging,"SaveGameInfo").isFile())throw new IOException("原存档不完整："+farm.getName());
                Files.move(staging.toPath(),target.toPath(),StandardCopyOption.ATOMIC_MOVE);
            }catch(Exception e){throw new IOException("导入失败，原存档未改动："+farm.getName(),e);}
        }
        atomic(marker,"copied-standard-files-only\n".getBytes(java.nio.charset.StandardCharsets.UTF_8));
    }
}
