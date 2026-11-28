package com.sync.cinderbox.cloud.core;

import java.io.*;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.MessageDigest;
import java.util.*;

/** Reads one immutable byte copy for viewing; has no sync/backup/baseline write API. */
public final class SaveDetailsReader {
    private static final long MAX_BYTES = 64L * 1024 * 1024;
    private SaveDetailsReader() { }

    public static SaveDetailsParser.Data local(File saves, String farm) throws IOException {
        requireFarm(farm);
        Path requested = saves.toPath().toAbsolutePath().normalize();
        if (!Files.isDirectory(requested))
            throw new IOException("本地存档目录不存在或不可安全读取");
        // Android's external-storage entry point can be a legitimate mount alias.
        // Fix that trusted root once, then reject links in the selected farm/files.
        Path root = requested.toRealPath();
        Path folder = root.resolve(farm), main = folder.resolve(farm);
        if (Files.isSymbolicLink(folder) || !Files.isDirectory(folder, LinkOption.NOFOLLOW_LINKS) || !folder.toRealPath().getParent().equals(root))
            throw new IOException("找不到这个本地农场，请刷新存档列表");
        BasicFileAttributes before = Files.readAttributes(main, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
        if (!before.isRegularFile() || Files.isSymbolicLink(main) || before.size() <= 0 || before.size() > MAX_BYTES)
            throw new IOException("主存档不存在或超过 64 MB，无法查看");
        byte[] raw;
        try (InputStream input = Files.newInputStream(main, LinkOption.NOFOLLOW_LINKS); ByteArrayOutputStream output = new ByteArrayOutputStream((int)Math.min(before.size(), 1024*1024))) {
            byte[] buffer = new byte[8192]; int n; long count = 0;
            while ((n = input.read(buffer)) != -1) { if ((count += n) > MAX_BYTES) throw new IOException("存档太大，无法查看"); output.write(buffer,0,n); }
            raw = output.toByteArray();
        }
        BasicFileAttributes after = Files.readAttributes(main, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
        if (!after.isRegularFile() || after.size() != before.size() || raw.length != before.size() || !after.lastModifiedTime().equals(before.lastModifiedTime()) || !Objects.equals(after.fileKey(), before.fileKey()))
            throw new IOException("存档刚刚发生变化，请稍后重新查看");
        return parsed(farm, raw);
    }

    public static SaveDetailsParser.Data cloud(RemoteStore remote, String farm) throws Exception {
        requireFarm(farm);
        Map<String,RemoteFile> all = remote.list();
        if (all == null) throw new IOException("暂时无法读取云存档列表，请稍后重试");
        List<RemoteFile> candidates = new ArrayList<>();
        for (Map.Entry<String,RemoteFile> item : all.entrySet()) {
            RemoteFile file = item.getValue();
            if (file == null || !Objects.equals(item.getKey(),file.path)) throw new IOException("云端存档列表校验失败，请刷新后重试");
            if (!file.path.endsWith("/"+farm+"/"+farm)) continue;
            remotePath(file.path);
            if (!file.path.contains("StardewValley/Saves/")) throw new IOException("云端存档位置无法识别");
            if (file.size <= 0 || file.size > MAX_BYTES) throw new IOException("云端主存档为空或超过 64 MB，无法查看");
            candidates.add(file);
        }
        if (candidates.isEmpty()) throw new IOException("云端没有这个农场的主存档，请刷新列表");
        candidates.sort(Comparator.comparing((RemoteFile f)->!f.path.contains("%WinAppDataRoaming%")).thenComparing(f->f.path));
        RemoteFile selected = candidates.get(0);
        for (RemoteFile other : candidates) if (selected.size != other.size || !selected.sha1.equals(other.sha1))
            throw new IOException("云端存在这个农场的多个不同版本，请先在同步页面处理冲突");
        byte[] raw = remote.download(selected.path);
        if (raw == null || raw.length != selected.size || raw.length > MAX_BYTES || !sha1(raw).equals(selected.sha1))
            throw new IOException("云存档下载校验失败，未修改任何本地存档，请重试");
        return parsed(farm, raw);
    }

    private static SaveDetailsParser.Data parsed(String farm, byte[] bytes) throws IOException {
        try { return SaveDetailsParser.parse(farm, bytes); }
        catch (IOException invalid) { throw new IOException("无法显示这个存档，文件可能不完整、已损坏或版本不受支持", invalid); }
    }
    private static void requireFarm(String farm) throws IOException {
        if (farm == null || farm.length() > 239 || farm.startsWith(".") || !farm.matches(".+_[0-9]+")) throw new IOException("农场名称无效，请重新选择存档");
        for(char c:farm.toCharArray()) if(Character.isISOControl(c)||c=='/'||c=='\\'||c==':') throw new IOException("农场名称无效，请重新选择存档");
    }
    private static void remotePath(String path) throws IOException {
        if (path.length() > 4096 || path.indexOf('\\') >= 0) throw new IOException("云端存档位置无效");
        for(char c:path.toCharArray()) if(Character.isISOControl(c)) throw new IOException("云端存档位置无效");
        for(String part:path.split("/",-1)) if(part.isEmpty()||".".equals(part)||"..".equals(part)) throw new IOException("云端存档位置无效");
    }
    private static String sha1(byte[] bytes) throws Exception {
        StringBuilder hex=new StringBuilder();for(byte b:MessageDigest.getInstance("SHA-1").digest(bytes))hex.append(String.format(Locale.ROOT,"%02x",b&255));return hex.toString();
    }
}
