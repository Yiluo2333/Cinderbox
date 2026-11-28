package com.sync.cinderbox.cloud;
import android.app.job.*;
public final class CloudJobService extends JobService {
    public boolean onStartJob(JobParameters p){CloudRuntime r=CloudRuntime.get(this);r.work.execute(()->{boolean retry=false;try{r.drain();retry=!r.boundSession();}catch(Exception e){r.note="待同步任务保留："+e.getMessage();retry=true;}finally{jobFinished(p,retry);}});return true;}
    public boolean onStopJob(JobParameters p){return true;}
}
