package com.sync.cinderbox.cloud.core;

import java.io.*;
import java.lang.reflect.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/** Exercises the actual same-filesystem swap and its interrupted sibling states. */
final class DirectorySwapTest {
    public static void main(String[] args) throws Exception { run(); }
    static void run() throws Exception {
        File root = Files.createTempDirectory("cinderbox-directory-swap-").toFile();
        try {
            File live = new File(root, "Tester_1"), source = new File(root, "private/replacement");
            write(new File(live,"old.txt"),"old");write(new File(source,"new.txt"),"new");
            write(new File(source,"nested/extra.json"),"preserved");
            String first=UUID.randomUUID().toString();swap(live,source,first);
            check(!new File(live,"old.txt").exists() && read(new File(live,"new.txt")).equals("new"),"whole directory replaced");
            check(read(new File(live,"nested/extra.json")).equals("preserved"),"nested bytes preserved");
            check(new File(source,"new.txt").isFile(),"private source retained");
            check(!sibling(live,first,"stage").exists()&&!sibling(live,first,"retired").exists(),"successful swap cleans its siblings");
            String second=UUID.randomUUID().toString();
            Files.move(live.toPath(),sibling(live,second,"retired").toPath(),StandardCopyOption.ATOMIC_MOVE);
            write(new File(sibling(live,second,"stage"),"partial.txt"),"interrupted");
            swap(live,source,second);
            check(new File(live,"new.txt").isFile()&&!new File(live,"partial.txt").exists(),"missing-live interrupted swap resumes from authoritative source");
            String third=UUID.randomUUID().toString();write(new File(sibling(live,third,"stage"),"partial.txt"),"interrupted-copy");
            swap(live,source,third);
            check(!new File(live,"partial.txt").exists(),"partial staging never reaches live tree");
            fails(()->swap(live,new File(root,"missing"),UUID.randomUUID().toString()),"missing source rejected");
            check(read(new File(live,"new.txt")).equals("new"),"failed preparation preserves live bytes");
            fails(()->swap(live,live,UUID.randomUUID().toString()),"overlap rejected");
            fails(()->swap(live,source,"../escape"),"swap identity traversal rejected");
            System.out.println("PASS: 10 directory-swap assertions; temporary filesystem only");
        } finally { remove(root); }
    }
    private static void swap(File destination,File source,String token)throws Exception {
        Method method=CloudSyncCore.class.getDeclaredMethod("replaceTree",File.class,File.class,String.class);method.setAccessible(true);
        try { method.invoke(null,destination,source,token); }
        catch(InvocationTargetException e){if(e.getCause() instanceof Exception)throw(Exception)e.getCause();throw e;}
    }
    private static File sibling(File live,String token,String suffix){return new File(live.getParentFile(),"."+live.getName()+".cloud-"+suffix+"-"+token);}
    private static void write(File file,String text)throws IOException{Files.createDirectories(file.getParentFile().toPath());Files.write(file.toPath(),text.getBytes(StandardCharsets.UTF_8));}
    private static String read(File file)throws IOException{return new String(Files.readAllBytes(file.toPath()),StandardCharsets.UTF_8);}
    private static void check(boolean condition,String message){if(!condition)throw new AssertionError(message);}
    private interface Checked {void run()throws Exception;}
    private static void fails(Checked checked,String message)throws Exception{try{checked.run();}catch(IOException|IllegalArgumentException expected){return;}throw new AssertionError(message);}
    private static void remove(File file)throws IOException{if(file.isDirectory()){File[] children=file.listFiles();if(children!=null)for(File child:children)remove(child);}Files.deleteIfExists(file.toPath());}
}
