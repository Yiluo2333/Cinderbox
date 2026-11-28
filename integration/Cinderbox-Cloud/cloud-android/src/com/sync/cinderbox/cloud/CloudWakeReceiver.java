package com.sync.cinderbox.cloud;
import android.content.*;
public final class CloudWakeReceiver extends BroadcastReceiver {
    public void onReceive(Context c,Intent intent){if(!"com.sync.cinderbox.SNAPSHOT_READY".equals(intent.getAction()))return;PendingResult pending=goAsync();CloudRuntime r=CloudRuntime.get(c);r.work.execute(()->{try{r.ingest();CloudRuntime.schedule(c,false);}catch(Exception e){r.note="快照任务校验失败："+e.getMessage();}finally{pending.finish();}});}
}
