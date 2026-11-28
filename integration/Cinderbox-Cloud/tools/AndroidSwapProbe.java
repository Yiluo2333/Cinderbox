package com.sync.cinderbox.cloud.probe;

import android.system.Os;
import android.system.OsConstants;
import android.system.StructStat;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/** Isolated storage experiment. Never targets application or game save paths. */
public final class AndroidSwapProbe {
    private static long start;
    private static int failures;
    private static String test = "setup";
    private static final String[] NAMES = {"SaveGameInfo", "Tester_1", "nested/extra.json"};

    public static void main(String[] args) throws Exception {
        if (args.length != 1 || !args[0].matches("/(sdcard/Download|sdcard|storage/emulated/0/Download|data/local/tmp)/CinderboxCloudSwapProbe/[a-zA-Z0-9-]+"))
            throw new IllegalArgumentException("Only a fresh dedicated probe root is allowed");
        File root = new File(args[0]);
        if (root.exists() || !root.mkdirs()) throw new IOException("Probe root must be new: " + root);
        start = System.nanoTime();
        event("begin", "root", root.getPath(), "java", System.getProperty("java.version"),
                "vm", System.getProperty("java.vm.name"), "canonical", root.getCanonicalPath());
        String[] cases = {"atomic-hot", "atomic-cold", "nio-hot", "file-hot", "os-hot", "shell-hot", "atomic-new", "atomic-delete-retired", "atomic-plain", "atomic-flat", "atomic-empty"};
        for (String name : cases) {
            test = name;
            try { runCase(new File(root, name), name); }
            catch (Throwable e) { failures++; event("case-error", "error", error(e)); }
        }
        event("complete", "cases", cases.length, "caseErrors", failures);
        System.out.println("PROBE_COMPLETED cases=" + cases.length + " errors=" + failures);
        System.out.flush();
    }

    private static void runCase(File base, String method) throws Exception {
        File live = new File(base, "Tester_1"), staged = new File(base, method.equals("atomic-plain")?"Tester_1-stage":".Tester_1.cloud-stage"), retired = new File(base, method.equals("atomic-plain")?"Tester_1-retired":".Tester_1.cloud-retired");
        if (!base.mkdirs()) throw new IOException("Cannot create case");
        if (!method.equals("atomic-new")) create(live, "old", method);
        create(staged, "new", method);
        FileInputStream held = new File(live,NAMES[0]).exists() ? new FileInputStream(new File(live, NAMES[0])) : null;
        try {
            if (!method.equals("atomic-cold")) { snapshot(live, "before-live"); snapshot(staged, "before-stage"); }
            long began = System.nanoTime();
            if (live.exists()) move(live, retired, method);
            event("move-retire", "elapsedUs", (System.nanoTime()-began)/1000);
            began = System.nanoTime();
            move(staged, live, method);
            event("move-publish", "elapsedUs", (System.nanoTime()-began)/1000);
            snapshot(live, "immediate-live");
            snapshot(staged, "immediate-stage");
            snapshot(retired, "immediate-retired");
            if (held != null) event("held-old-fd", "read", readStream(held));
            if (method.equals("atomic-delete-retired")) {
                try { remove(retired); event("delete-retired", "ok", true); }
                catch (Throwable e) { event("delete-retired", "error", error(e)); }
                snapshot(live, "after-delete-live");
            }
            Thread.sleep(50); snapshot(live, "50ms-live");
            Thread.sleep(450); snapshot(live, "500ms-live");
            Thread.sleep(1500); snapshot(live, "2000ms-live");
            event("shell-read", "output", process("/system/bin/cat", new File(live, NAMES[0]).getPath()));
        } finally { if (held != null) held.close(); }
    }

    private static void move(File from, File to, String method) throws Exception {
        if (method.startsWith("atomic")) Files.move(from.toPath(), to.toPath(), StandardCopyOption.ATOMIC_MOVE);
        else if (method.startsWith("nio")) Files.move(from.toPath(), to.toPath());
        else if (method.startsWith("file")) { if (!from.renameTo(to)) throw new IOException("renameTo returned false"); }
        else if (method.startsWith("os")) Os.rename(from.getPath(), to.getPath());
        else { String result = process("/system/bin/mv", from.getPath(), to.getPath()); event("shell-move", "output", result); if(!result.startsWith("exit=0 "))throw new IOException(result); }
    }

    private static void snapshot(File root, String phase) {
        List<Object> files = new ArrayList<>();
        for (String name : NAMES) {
            File file = new File(root, name);
            Map<String,Object> item = new LinkedHashMap<>(); item.put("name", name);
            item.put("exists", file.exists()); item.put("isFile", file.isFile()); item.put("length", file.length());
            item.put("lstat", stat(file));
            try { item.put("canonical", file.getCanonicalPath()); } catch (Throwable e) { item.put("canonicalError", error(e)); }
            try { item.put("javaRead", readStream(new FileInputStream(file))); } catch (Throwable e) { item.put("javaError", error(e)); }
            try { item.put("nioRead", new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8)); } catch (Throwable e) { item.put("nioError", error(e)); }
            try { item.put("dotRead", readStream(new FileInputStream(new File(root, "./" + name)))); } catch (Throwable e) { item.put("dotError", error(e)); }
            try {
                FileDescriptor fd = Os.open(file.getPath(), OsConstants.O_RDONLY, 0);
                item.put("osRead", readStream(new FileInputStream(fd)));
            } catch (Throwable e) { item.put("osError", error(e)); }
            files.add(item);
        }
        event(phase, "path", root.getPath(), "exists", root.exists(), "lstat", stat(root), "list", root.list(), "files", files);
    }

    private static Object stat(File f) {
        try { StructStat s = Os.lstat(f.getPath()); return "dev="+s.st_dev+" ino="+s.st_ino+" mode="+s.st_mode+" size="+s.st_size; }
        catch (Throwable e) { return error(e); }
    }
    private static void create(File root, String version, String method) throws IOException {
        if(!root.mkdirs())throw new IOException("mkdir root failed");
        if(method.equals("atomic-empty"))return;
        for (String name : NAMES) { if(method.equals("atomic-flat")&&name.contains("/"))continue; File f = new File(root, name); if (!f.getParentFile().isDirectory() && !f.getParentFile().mkdirs()) throw new IOException("mkdir failed");
            try (FileOutputStream out = new FileOutputStream(f)) { out.write((version+":"+name).getBytes(StandardCharsets.UTF_8)); out.getFD().sync(); } }
    }
    private static void remove(File root) throws IOException {
        if (!root.exists()) return; if (root.isDirectory()) { File[] files=root.listFiles(); if(files==null)throw new IOException("list failed"); for(File f:files)remove(f); }
        Files.delete(root.toPath());
    }
    private static String readStream(InputStream in) throws IOException {
        try (InputStream close = in; ByteArrayOutputStream out = new ByteArrayOutputStream()) { byte[] b=new byte[1024];int n;while((n=in.read(b))!=-1)out.write(b,0,n);return new String(out.toByteArray(),StandardCharsets.UTF_8); }
    }
    private static String process(String... args) throws Exception {
        Process p = new ProcessBuilder(args).redirectErrorStream(true).start();
        String output = readStream(p.getInputStream()); int code = p.waitFor(); return "exit="+code+" "+output.trim();
    }
    private static String error(Throwable e) { return e.getClass().getSimpleName()+": "+e.getMessage(); }
    private static void event(String phase, Object... pairs) {
        Map<String,Object> map=new LinkedHashMap<>();map.put("case",test);map.put("phase",phase);map.put("elapsedMs",(System.nanoTime()-start)/1000000);
        for(int i=0;i<pairs.length;i+=2)map.put(pairs[i].toString(),pairs[i+1]);System.out.println(json(map));System.out.flush();
    }
    private static String json(Object value) {
        if(value==null)return "null";if(value instanceof Boolean||value instanceof Number)return value.toString();
        if(value instanceof Map){StringBuilder b=new StringBuilder("{");boolean first=true;for(Object entry:((Map<?,?>)value).entrySet()){Map.Entry<?,?> e=(Map.Entry<?,?>)entry;if(!first)b.append(',');first=false;b.append(json(e.getKey())).append(':').append(json(e.getValue()));}return b.append('}').toString();}
        if(value instanceof Iterable){StringBuilder b=new StringBuilder("[");boolean first=true;for(Object item:(Iterable<?>)value){if(!first)b.append(',');first=false;b.append(json(item));}return b.append(']').toString();}
        if(value instanceof Object[])return json(Arrays.asList((Object[])value));
        String s=value.toString();StringBuilder b=new StringBuilder("\"");for(int i=0;i<s.length();i++){char c=s.charAt(i);if(c=='\"'||c=='\\')b.append('\\').append(c);else if(c=='\n')b.append("\\n");else if(c=='\r')b.append("\\r");else if(c=='\t')b.append("\\t");else if(c<32)b.append('?');else b.append(c);}return b.append('\"').toString();
    }
}
