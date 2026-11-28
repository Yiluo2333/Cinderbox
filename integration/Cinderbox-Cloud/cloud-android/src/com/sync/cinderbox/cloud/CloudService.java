package com.sync.cinderbox.cloud;
import android.app.Service;
import android.content.Intent;
import android.os.*;
public final class CloudService extends Service {
    private Messenger messenger;
    public void onCreate(){super.onCreate();CloudRuntime runtime=CloudRuntime.get(this);messenger=new Messenger(new Handler(Looper.getMainLooper(),m->{if(m.what==CloudIpc.REQUEST)runtime.handle(m.getData(),m.replyTo);return true;}));}
    public IBinder onBind(Intent intent){return messenger.getBinder();}
}
