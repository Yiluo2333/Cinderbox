package com.sync.cinderbox.cloud;

import java.util.HashSet;
import java.util.Set;

/** Bounded ownership of a user-requested authentication, independent of UI bindings. */
final class CloudAuthKeepAlive {
    static final long PREPARE_TIMEOUT_MS=10_000L, AUTH_TIMEOUT_MS=330_000L, CHECK_INTERVAL_MS=500L;
    interface Host {
        void start();
        void renew();
        void stop();
        void cancelAuthentication();
        boolean authenticationBusy();
        void post(Runnable task,long delay);
        void remove(Runnable task);
    }
    private final Host host;
    private final Set<Request> requests=new HashSet<>();
    private boolean active,startedAuthentication;
    private long timeoutVersion,checkVersion;
    private Runnable check,timeout;
    CloudAuthKeepAlive(Host host){this.host=host;}
    synchronized boolean active(){return active;}
    synchronized void prepare(){
        if(active)return;
        host.start();active=true;startedAuthentication=false;
        scheduleTimeout(PREPARE_TIMEOUT_MS);
    }
    synchronized Request begin(){
        if(!active){host.start();active=true;startedAuthentication=false;}
        else try{host.renew();}catch(RuntimeException error){finish(true);throw error;}
        Request request=new Request();requests.add(request);scheduleTimeout(AUTH_TIMEOUT_MS);scheduleCheck();return request;
    }
    private void scheduleTimeout(long delay){
        if(timeout!=null)host.remove(timeout);
        final long version=++timeoutVersion;timeout=()->{synchronized(CloudAuthKeepAlive.this){if(version==timeoutVersion)finish(true);}};host.post(timeout,delay);
    }
    private void scheduleCheck(){
        if(check!=null)host.remove(check);
        final long version=++checkVersion;check=()->{synchronized(CloudAuthKeepAlive.this){
            if(version!=checkVersion)return;
            check=null;if(!active)return;
            if(requests.isEmpty()&&!host.authenticationBusy())finish(false);else scheduleCheck();
        }};host.post(check,CHECK_INTERVAL_MS);
    }
    synchronized void cancel(){finish(true);}
    private void finish(boolean cancel){
        if(!active)return;active=false;
        ++timeoutVersion;++checkVersion;
        for(Request request:requests)request.valid=false;requests.clear();
        if(check!=null)host.remove(check);if(timeout!=null)host.remove(timeout);check=null;timeout=null;
        // A completed login/transfer may win the race with a cancel tap or timeout.
        // Terminating a lifetime must still release its Android resources safely.
        try{if(cancel&&startedAuthentication)host.cancelAuthentication();}
        catch(RuntimeException ignored){}
        finally{startedAuthentication=false;try{host.stop();}catch(RuntimeException ignored){}}
    }
    final class Request {
        private volatile boolean valid=true;
        boolean active(){return valid;}
        /** Cancellation and starting a replacement cannot pass each other at this boundary. */
        void authenticate(Runnable action){synchronized(CloudAuthKeepAlive.this){
            if(!active||!valid)throw new IllegalStateException("Steam 登录请求已取消或过期，请重新点击登录");
            action.run();startedAuthentication=true;
        }}
        void completed(){synchronized(CloudAuthKeepAlive.this){
            if(!valid)return;valid=false;requests.remove(this);if(active)scheduleCheck();
        }}
    }
}
