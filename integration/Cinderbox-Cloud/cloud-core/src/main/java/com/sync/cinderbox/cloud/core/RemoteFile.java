package com.sync.cinderbox.cloud.core;

import java.util.Locale;

public final class RemoteFile {
    public final String path;
    /** Lowercase SHA-1 hex of the exact bytes download() returns. */
    public final String sha1;
    public final long size;
    public final long timestamp;

    public RemoteFile(String path, String sha1, long size, long timestamp) {
        if (path == null || sha1 == null || !sha1.matches("[0-9a-fA-F]{40}") || size < 0) {
            throw new IllegalArgumentException("Invalid remote file metadata");
        }
        this.path = path;
        this.sha1 = sha1.toLowerCase(Locale.ROOT);
        this.size = size;
        this.timestamp = timestamp;
    }
}
