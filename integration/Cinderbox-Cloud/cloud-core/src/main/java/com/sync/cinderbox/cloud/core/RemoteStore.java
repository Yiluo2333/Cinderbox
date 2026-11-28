package com.sync.cinderbox.cloud.core;

import java.util.Map;

/** Blocking network boundary. Paths are the original Steam Cloud paths, never local paths. */
public interface RemoteStore {
    Map<String, RemoteFile> list() throws Exception;
    byte[] download(String path) throws Exception;
    void upload(String path, byte[] bytes) throws Exception;
}
