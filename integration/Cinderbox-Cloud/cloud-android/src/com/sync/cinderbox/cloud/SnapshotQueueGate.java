package com.sync.cinderbox.cloud;

import java.io.*;
import java.nio.file.*;
import java.security.*;
import java.util.*;

/** A delayed external snapshot is eligible only while it still represents current saves. */
final class SnapshotQueueGate {
    private static final long MAX_FILE=64L*1024*1024;
    static boolean matchesCurrent(File snapshot,File live,String farm)throws IOException {
        if(!live.exists())return false;
        Map<String,String> captured=fingerprint(snapshot,farm),before=fingerprint(live,farm);
        if(!captured.equals(before))return false;
        if(!before.equals(fingerprint(live,farm)))throw new IOException("存档正在变化；保留任务等待下次检查");
        return true;
    }
    private static Map<String,String> fingerprint(File folder,String farm)throws IOException {
        if(Files.isSymbolicLink(folder.toPath())||!folder.isDirectory())throw new IOException("存档或快照目录非法");
        Map<String,String> out=new TreeMap<>();
        for(String name:new String[]{farm,"SaveGameInfo",farm+"_old","SaveGameInfo_old"}){
            File file=new File(folder,name);
            if(!file.exists())continue;
            if(Files.isSymbolicLink(file.toPath())||!file.isFile()||file.length()>MAX_FILE)throw new IOException("标准存档文件非法");
            long length=file.length();
            try{
                MessageDigest hash=MessageDigest.getInstance("SHA-256");long total=0;
                try(InputStream in=new FileInputStream(file)){byte[] buffer=new byte[65536];int count;while((count=in.read(buffer))!=-1){total+=count;if(total>MAX_FILE)throw new IOException("标准存档文件过大");hash.update(buffer,0,count);}}
                if(total!=length||file.length()!=length)throw new IOException("存档读取期间长度发生变化");
                out.put(name,length+":"+Base64.getEncoder().encodeToString(hash.digest()));
            }catch(NoSuchAlgorithmException e){throw new IOException("SHA-256 unavailable",e);}
        }
        if(!out.containsKey(farm)||!out.containsKey("SaveGameInfo"))throw new IOException("标准存档缺少主文件");
        return out;
    }
}
