package com.sync.cinderbox.cloud.core;

public final class Result {
    public enum Status { NO_CHANGES, UPLOADED, DOWNLOADED, CONFLICT }
    public final Status status;
    public final String message;
    public final int changedFiles;
    public final String transactionId;

    public Result(Status status, String message, int changedFiles, String transactionId) {
        this.status = status;
        this.message = message;
        this.changedFiles = changedFiles;
        this.transactionId = transactionId;
    }
}
