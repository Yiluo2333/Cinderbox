package com.sync.cinderbox.cloud;

import android.app.job.*;
import android.content.*;
import android.database.Cursor;
import android.database.sqlite.*;
import android.net.*;
import android.os.*;
import org.json.*;
import java.io.*;
import java.net.*;
import java.nio.channels.FileLock;
import java.nio.file.Files;
import java.util.*;
import java.util.concurrent.*;
import com.sync.cinderbox.cloud.core.*;
import com.sync.cinderbox.cloud.network.*;

/** The only owner of cloud account state, network and durable delivery queue. */
final class CloudRuntime {
    private static CloudRuntime singleton;
    static synchronized CloudRuntime get(Context c){if(singleton==null)singleton=new CloudRuntime(c.getApplicationContext());return singleton;}
    final Context context; final ExecutorService work=Executors.newSingleThreadExecutor();
    final NetworkFacade network; final SQLiteDatabase db;
    final ArrayList<Messenger> observers=new ArrayList<>();
    volatile String note="正在恢复云会话";volatile boolean busy;
    private static final class AccountName {final String account,name;AccountName(String id,String value){account=id==null?"":id;name=value==null?"":value;}}
    private volatile AccountName accountName=new AccountName("","");
    private static final class GuardRequest {final String kind,detail;GuardRequest(String k,String d){kind=k==null?"":k;detail=d==null?"":d;}}
    private volatile GuardRequest guardRequest=new GuardRequest("","");
    private CloudRuntime(Context c){
        context=c;CloudLoginDiagnostics.started(c);
        db=new SQLiteOpenHelper(c,"cloud-delivery.db",null,2){
            public void onCreate(SQLiteDatabase d){d.execSQL("CREATE TABLE delivery_sequence(id INTEGER PRIMARY KEY AUTOINCREMENT)");d.execSQL("CREATE TABLE snapshots(id TEXT PRIMARY KEY,platform TEXT NOT NULL,farm TEXT NOT NULL,path TEXT NOT NULL,account TEXT NOT NULL,generation INTEGER NOT NULL,state TEXT NOT NULL,error TEXT NOT NULL DEFAULT '',created INTEGER NOT NULL,sequence INTEGER NOT NULL)");}
            public void onUpgrade(SQLiteDatabase d,int old,int current){
                if(old!=1||current!=2)throw new IllegalStateException("Unsupported queue upgrade");
                d.execSQL("CREATE TABLE delivery_sequence(id INTEGER PRIMARY KEY AUTOINCREMENT)");
                d.execSQL("ALTER TABLE snapshots ADD COLUMN sequence INTEGER NOT NULL DEFAULT 0");
                d.execSQL("INSERT INTO delivery_sequence(id) SELECT rowid FROM snapshots ORDER BY rowid");
                d.execSQL("UPDATE snapshots SET sequence=rowid");
                d.execSQL("UPDATE snapshots SET state='STALE',error='旧版队列升级后需要从当前存档重新比较；历史快照已保留' WHERE state IN ('PENDING','ERROR','CONFLICT')");
            }
        }.getWritableDatabase();
        network=new NetworkFacade(c,new File(CloudPaths.state(c),"session"),new NetworkFacade.Listener(){
            public void onState(String s,String m){CloudLoginDiagnostics.record(c,loginDiagnosticEvent(s));guardRequest=new GuardRequest("","");note=m;event();}
            public void onAuth(String id,String name){guardRequest=new GuardRequest("","");accountName=new AccountName(id,name);note="已登录 "+name+"，SteamID "+id;event();schedule(c,false);}
            public void onGuard(String kind,String detail){guardRequest=new GuardRequest(kind,detail);event();}
            public void onQr(String url){Bundle b=status();b.putString("qr",url);broadcast(b);}
            public void onError(String code,String message){CloudLoginDiagnostics.record(c,"AUTH_ERROR");guardRequest=new GuardRequest("","");note=code+"："+message;event();}
        });
        network.restoreSession();schedule(c,true);
    }
    private static String loginDiagnosticEvent(String state){
        if(state==null)return null;
        switch(state){
            case "CONNECTING":return "AUTH_CONNECTING";
            case "AUTHENTICATING":return "AUTH_AUTHENTICATING";
            case "WAITING_GUARD":return "AUTH_WAITING_GUARD";
            case "WAITING_QR":return "AUTH_WAITING_QR";
            case "LOGGING_IN":return "AUTH_LOGGING_IN";
            case "LOGGED_IN":return "AUTH_LOGGED_IN";
            case "IDLE":return "AUTH_IDLE";
            case "ERROR":return "AUTH_ERROR";
            default:return null;
        }
    }
    private static boolean sameMessenger(Messenger a,Messenger b){return a!=null&&b!=null&&Objects.equals(a.getBinder(),b.getBinder());}
    synchronized void observe(Messenger m){if(m!=null){boolean found=false;for(Messenger existing:observers)if(sameMessenger(existing,m)){found=true;break;}if(!found)observers.add(m);}Bundle b=status();if(!currentContext(b))b=status();if(currentContext(b))CloudIpc.send(m,CloudIpc.EVENT,b);}
    synchronized void unobserve(Messenger m){observers.removeIf(existing->sameMessenger(existing,m));}
    private boolean currentContext(Bundle b){return currentAccount().equals(b.getString("account","unbound"));}
    synchronized void broadcast(Bundle b){if(currentContext(b))for(Messenger m:new ArrayList<>(observers))CloudIpc.send(m,CloudIpc.EVENT,b);}
    void event(){broadcast(status());}
    Bundle status(){
        Bundle b=CloudIpc.result("status","OK",note);String id=network==null?"":network.getSteamId(),owner=currentAccount();AccountName display=accountName;
        b.putString("steamId",id==null?"":id);b.putString("boundAccount",owner);b.putString("account",owner);b.putString("platform","");b.putString("farm","");b.putString("accountName",id!=null&&id.equals(display.account)?display.name:"");b.putString("steamName",id!=null&&id.equals(display.account)?display.name:"");b.putBoolean("authenticated",network!=null&&network.isAuthenticated());b.putBoolean("busy",busy);
        GuardRequest verification=guardRequest;b.putString("guard",verification.kind);b.putString("guardDetail",verification.detail);
        b.putBoolean("localAccountDesktopConfirmed",account(owner)&&owner.equals(liveOwner("desktop")));
        b.putBoolean("localAccountMobileConfirmed",account(owner)&&owner.equals(liveOwner("mobile")));
        String query=account(owner)?"SELECT state,COUNT(*) FROM snapshots WHERE account=? AND state!='DONE' GROUP BY state":"SELECT state,COUNT(*) FROM snapshots WHERE account=? AND state='UNBOUND' GROUP BY state";
        synchronized(db){try(Cursor row=db.rawQuery(query,new String[]{owner})){StringBuilder s=new StringBuilder();while(row.moveToNext())s.append(row.getString(0)).append(": " ).append(row.getInt(1)).append("  ");b.putString("queue",s.toString());}}
        b.putString("scheduler",schedulerStatus(context));
        b.putString("loginDiagnostics",CloudLoginDiagnostics.report(context));
        return b;
    }
    String bound(){return context.getSharedPreferences("cloud-binding",0).getString("steamId","unbound");}
    private String currentAccount(){String id=bound();return account(id)?id:"unbound";}
    private static final class AccountContextException extends IOException {AccountContextException(){super("账号上下文已变化，请刷新后重试");}}
    private void requireExpectedAccount(Bundle request)throws IOException {String expected=request.getString("expectedAccount","");if(expected!=null&&!expected.isEmpty()&&!expected.equals(currentAccount()))throw new AccountContextException();}
    private Bundle responseContext(Bundle response,Bundle request){String owner=currentAccount(),source=response.getString("account");if(source!=null&&!source.equals(owner))response=CloudIpc.result(request.getString("op","status"),"ERROR","账号上下文已变化，请刷新后重试");response.putLong("requestId",request.getLong("requestId",0));response.putString("platform",request.getString("platform",response.getString("platform","desktop")));response.putString("farm",request.getString("farm",""));response.putString("account",owner);return response;}
    boolean boundSession(){return network.isAuthenticated()&&!"unbound".equals(bound())&&bound().equals(network.getSteamId());}
    private static boolean account(String id){return id!=null&&id.matches("[1-9][0-9]{0,19}");}
    private String requireLocalAccount()throws IOException {String id=bound();if(!account(id))throw new IOException("请先确认存档所属的 Steam 账号绑定");return id;}
    private String liveOwner(String platform){return context.getSharedPreferences("cloud-binding",0).getString("liveOwner-"+platform,"unbound");}
    private void setLiveOwner(String platform,String id)throws IOException {if(!context.getSharedPreferences("cloud-binding",0).edit().putString("liveOwner-"+platform,id).commit())throw new IOException("无法持久保存本地存档归属");}
    private void requireLiveOwner(String platform)throws Exception {
        String id=requireLocalAccount();if(id.equals(liveOwner(platform)))return;
        if(new CloudSyncCore(new File(CloudPaths.state(context),"sync"),CloudPaths.saves(platform),id,platform).listFarmNames().isEmpty()){
            File[] dirs=CloudPaths.saves(platform).listFiles(File::isDirectory);if(dirs==null)throw new IOException("无法读取本地存档目录");
            boolean hasFarm=false;for(File f:dirs)if(safe(f.getName()))hasFarm=true;
            if(!hasFarm){setLiveOwner(platform,id);return;}
        }
        throw new IOException("当前 "+platform+" 本地存档尚未确认属于此 Steam 账号。请在云存档页面明确确认本地存档归属后继续。");
    }
    /** Run under the process-shared game lock, before any offline launch decision. */
    private void recoverAllScopes(String platform)throws Exception {
        File saves=CloudPaths.saves(platform),root=new File(CloudPaths.state(context),"sync");
        if(!root.exists())return;if(!root.isDirectory()||Files.isSymbolicLink(root.toPath()))throw new IOException("云同步状态目录非法");
        File[] accounts=root.listFiles();if(accounts==null)throw new IOException("无法读取云同步恢复目录");
        Arrays.sort(accounts,Comparator.comparing(File::getName));
        for(File owner:accounts){if(!account(owner.getName()))continue;if(!owner.isDirectory()||Files.isSymbolicLink(owner.toPath()))throw new IOException("云同步账号状态目录非法");
            File scope=new File(owner,platform);if(scope.exists()){int recovered=new CloudSyncCore(root,saves,owner.getName(),platform).recover();if(recovered>0&&!owner.getName().equals(liveOwner(platform))){setLiveOwner(platform,"unbound");CloudPaths.context(context,platform);}}}
    }
    private FileLock idleLock()throws Exception {if(busy)throw new IOException("同步途中不能切换账号或存档归属");FileLock lock=CloudPaths.lock(context);if(lock==null)throw new IOException("游戏运行中不能切换账号或存档归属");return lock;}
    private boolean connected(){ConnectivityManager cm=(ConnectivityManager)context.getSystemService(Context.CONNECTIVITY_SERVICE);if(cm==null)return true;Network active=cm.getActiveNetwork();if(active==null)return false;NetworkCapabilities caps=cm.getNetworkCapabilities(active);return caps!=null&&caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET);}
    private static final class OfflineException extends IOException {OfflineException(Exception cause){super("网络连接中断，未完成远端比较；本地存档及待同步任务已保留",cause);}}
    private boolean networkFailure(Exception error){
        if(error instanceof IOException&&!connected())return true;
        for(Throwable cause=error;cause!=null;cause=cause.getCause()){
            if(cause instanceof UnknownHostException||cause instanceof ConnectException||cause instanceof NoRouteToHostException||cause instanceof SocketTimeoutException||cause instanceof SocketException||"kotlinx.coroutines.TimeoutCancellationException".equals(cause.getClass().getName()))return true;
            if(cause.getCause()==cause)break;
        }
        return !network.isAuthenticated()&&error instanceof IllegalStateException&&("Steam is not authenticated".equals(error.getMessage())||"Steam session identity changed or disconnected".equals(error.getMessage()));
    }
    private static final Map<Integer,String> scheduleWarnings=new HashMap<>();
    /** True means the system accepted this request and its result was recorded, not that a job ran. */
    static synchronized boolean schedule(Context c,boolean periodic){
        int id=periodic?47011:47012;String key=Integer.toString(id);SharedPreferences prefs;
        try{
            prefs=c.getSharedPreferences("cloud-scheduler",0);
            // A killed process must leave uncertainty visible, never a stale success claim.
            if(!prefs.edit().putString(key+"-state","PENDING").putString(key+"-detail","").putLong(key+"-requestedAt",System.currentTimeMillis()).commit())
                throw new IOException("schedule journal commit failed");
        }catch(Exception e){scheduleWarnings.put(id,"无法持久记录后台调度请求（"+e.getClass().getSimpleName()+"）；未发起新请求，请稍后重试");return false;}
        String state="REJECTED",detail;
        try{
            JobScheduler scheduler=(JobScheduler)c.getSystemService(Context.JOB_SCHEDULER_SERVICE);
            if(scheduler==null)detail="JobScheduler 不可用";
            else{
                JobInfo.Builder b=new JobInfo.Builder(id,new ComponentName(c,CloudJobService.class)).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).setBackoffCriteria(30000,JobInfo.BACKOFF_POLICY_EXPONENTIAL);
                if(periodic)b.setPeriodic(15*60*1000L);else b.setMinimumLatency(1500);
                int result=scheduler.schedule(b.build());
                if(result==JobScheduler.RESULT_SUCCESS){state="ACCEPTED";detail="";}else detail="返回码 "+result;
            }
        }catch(Exception e){detail=e.getClass().getSimpleName();}
        try{
            if(!prefs.edit().putString(key+"-state",state).putString(key+"-detail",detail).commit())throw new IOException("schedule outcome commit failed");
        }catch(Exception e){scheduleWarnings.put(id,"无法持久记录后台调度结果（"+e.getClass().getSimpleName()+"）；结果待确认，请重试后台调度");return false;}
        scheduleWarnings.remove(id);return "ACCEPTED".equals(state);
    }
    static synchronized String schedulerStatus(Context c){
        try{
            SharedPreferences prefs=c.getSharedPreferences("cloud-scheduler",0);StringBuilder text=new StringBuilder();
            for(int id:new int[]{47011,47012}){
                if(text.length()>0)text.append('\n');text.append(id==47011?"定期重试：":"事件重试：");
                String warning=scheduleWarnings.get(id);if(warning!=null){text.append(warning);continue;}
                String key=Integer.toString(id),state=prefs.getString(key+"-state","UNKNOWN"),detail=prefs.getString(key+"-detail","");
                if("ACCEPTED".equals(state))text.append("上次请求已获系统接受（不代表已执行，仍受网络和系统策略限制）");
                else if("REJECTED".equals(state))text.append("未获系统接受（").append(detail).append("）；任务仍保留，可重试后台调度");
                else if("PENDING".equals(state))text.append("结果待确认；任务仍保留，请重试后台调度");
                else text.append("尚未请求后台调度");
            }
            return text.toString();
        }catch(Exception e){return "后台调度状态无法读取（"+e.getClass().getSimpleName()+"）；请稍后重试后台调度";}
    }
    private void requireBound()throws IOException {if(!boundSession())throw new IOException("请先登录并确认当前 Steam 账号绑定");}
    private RemoteStore remote(){final RemoteStore pinned=network.asRemoteStore();return new RemoteStore(){
        public Map<String,RemoteFile> list()throws Exception{try{return pinned.list();}catch(Exception e){if(networkFailure(e))throw new OfflineException(e);throw e;}}
        public byte[] download(String path)throws Exception{try{return pinned.download(path);}catch(Exception e){if(networkFailure(e))throw new OfflineException(e);throw e;}}
        public void upload(String path,byte[] bytes)throws Exception{try{pinned.upload(path,bytes);}catch(Exception e){if(networkFailure(e))throw new OfflineException(e);throw e;}}
    };}
    private CloudSyncCore core(String platform)throws Exception{return new CloudSyncCore(new File(CloudPaths.state(context),"sync"),CloudPaths.saves(platform),bound(),platform);}
    private static String farm(String path){String normalized=path.replace('\\','/');int pos=normalized.indexOf("Saves/");if(pos<0)return null;String[] parts=normalized.substring(pos+6).split("/");return parts.length==2&&safe(parts[0])?parts[0]:null;}
    static boolean safe(String s){if(s==null||s.length()>239||s.startsWith(".")||!s.matches(".+_[0-9]+"))return false;for(char c:s.toCharArray())if(c<32||c=='/'||c==92)return false;return true;}
    Set<String> farms(String p,RemoteStore r)throws Exception {Set<String> names=new TreeSet<>();File[] files=CloudPaths.saves(p).listFiles(File::isDirectory);if(files==null)throw new IOException("无法读取本地存档目录");for(File f:files)if(safe(f.getName()))names.add(f.getName());if(r!=null)for(String path:r.list().keySet()){String name=farm(path);if(name!=null)names.add(name);}return names;}
    private static int queueRank(String state){if("CONFLICT".equals(state))return 6;if("ERROR".equals(state))return 5;if("PENDING".equals(state))return 4;if("UNBOUND".equals(state))return 3;if("STALE".equals(state))return 2;if("DONE".equals(state))return 1;return 0;}
    private Bundle listFarms(String platform)throws Exception {
        String owner=currentAccount();Set<String> local=farms(platform,null),cloud=new TreeSet<>(),names=new TreeSet<>(local);boolean known=false;
        String message="离线本地农场列表；仅同步标准存档，QuickSave 排除";
        if(boundSession()&&connected())try{Map<String,RemoteFile> manifest=remote().list();if(manifest==null)throw new IOException("云端清单为空响应");for(String path:manifest.keySet()){String name=farm(path);if(name!=null)cloud.add(name);}known=true;message="本地及云端农场列表；仅同步标准存档，QuickSave 排除";}catch(OfflineException e){message="网络中断，显示本地农场列表；待同步任务已保留";}
        names.addAll(cloud);Map<String,Map<String,Integer>> queued=new HashMap<>();String query=account(owner)?"SELECT farm,state,COUNT(*) FROM snapshots WHERE account=? AND platform=? GROUP BY farm,state":"SELECT farm,state,COUNT(*) FROM snapshots WHERE account=? AND platform=? AND state='UNBOUND' GROUP BY farm,state";
        synchronized(db){try(Cursor row=db.rawQuery(query,new String[]{owner,platform})){while(row.moveToNext())queued.computeIfAbsent(row.getString(0),ignored->new TreeMap<>()).put(row.getString(1),row.getInt(2));}}
        ArrayList<Bundle> details=new ArrayList<>();for(String name:names){Bundle detail=new Bundle();detail.putString("farm",name);detail.putBoolean("localPresent",local.contains(name));detail.putBoolean("cloudKnown",known);detail.putBoolean("cloudPresent",known&&cloud.contains(name));String state="";StringBuilder summary=new StringBuilder();Map<String,Integer> counts=queued.get(name);if(counts!=null)for(Map.Entry<String,Integer> entry:counts.entrySet()){if(queueRank(entry.getKey())>queueRank(state))state=entry.getKey();if(summary.length()>0)summary.append("  ");summary.append(entry.getKey()).append(": ").append(entry.getValue());}detail.putString("queueState",state);detail.putString("note",summary.toString());details.add(detail);}
        Bundle out=CloudIpc.result("list","OK",message);out.putStringArrayList("farms",new ArrayList<>(names));out.putParcelableArrayList("farmDetails",details);out.putBoolean("cloudKnown",known);out.putString("platform",platform);out.putString("account",owner);return out;
    }
    void ingest()throws Exception {
        for(String p:new String[]{"desktop","mobile"}){File root=new File(CloudPaths.platform(p),"CloudSnapshots");File[] dirs=root.listFiles(File::isDirectory);if(dirs==null)continue;
            for(File folder:dirs){if(!folder.getName().matches("[A-Za-z0-9-]{20,64}"))continue;File ready=new File(folder,"ready.json");if(!ready.isFile())continue;
                String key=p+":"+folder.getName();synchronized(db){try(Cursor exists=db.rawQuery("SELECT id FROM snapshots WHERE id=?",new String[]{key})){if(exists.moveToFirst())continue;}}
                JSONObject o=CloudPaths.read(ready);String f=o.getString("farm"),account=o.optString("steamId","unbound");if(!safe(f)||!p.equals(o.getString("platform"))||!folder.getName().equals(o.getString("snapshot"))||!account.matches("(?:[0-9]{15,20}|unbound)"))throw new IOException("快照元数据非法");
                JSONArray entries=o.getJSONArray("files");if(entries.length()<2||entries.length()>4)throw new IOException("标准存档文件数量错误");Set<String> seen=new HashSet<>();
                for(int i=0;i<entries.length();i++){JSONObject e=entries.getJSONObject(i);String name=e.getString("path");if(!Arrays.asList(f,"SaveGameInfo",f+"_old","SaveGameInfo_old").contains(name)||!seen.add(name))throw new IOException("快照包含非标准文件");File file=new File(folder,name);if(!file.isFile()||file.length()!=e.getLong("length")||!CloudPaths.hash(file).equals(e.getString("sha256")))throw new IOException("快照校验失败");}
                if(!seen.contains(f)||!seen.contains("SaveGameInfo"))throw new IOException("快照缺少主存档");
                ContentValues v=new ContentValues();v.put("id",key);v.put("platform",p);v.put("farm",f);v.put("path",folder.getCanonicalPath());v.put("account",account);v.put("generation",o.optLong("bindingGeneration",0));v.put("state","unbound".equals(account)?"UNBOUND":"PENDING");v.put("created",System.currentTimeMillis());
                synchronized(db){db.beginTransaction();try{long sequence=db.insertOrThrow("delivery_sequence","id",new ContentValues());if(sequence<=0)throw new IOException("无法分配持久快照序号");v.put("sequence",sequence);db.insertOrThrow("snapshots",null,v);db.setTransactionSuccessful();}finally{db.endTransaction();}}
            }
        }
    }
    void drain()throws Exception {
        ingest();if(!boundSession())return;busy=true;
        try{List<String[]> rows=new ArrayList<>();synchronized(db){try(Cursor c=db.rawQuery("SELECT id,platform,farm,path,generation,sequence FROM snapshots WHERE account=? AND state IN ('PENDING','ERROR') ORDER BY sequence",new String[]{bound()})){while(c.moveToNext())rows.add(new String[]{c.getString(0),c.getString(1),c.getString(2),c.getString(3),c.getString(4),c.getString(5)});}}
            for(String[] row:rows){try{
                    long generation=context.getSharedPreferences("cloud-binding",0).getLong("generation",0),sequence=Long.parseLong(row[5]);
                    if(Long.parseLong(row[4])!=generation||sequence<=0){queueState(row[0],"STALE","绑定版本已变化；历史快照保留，请从当前存档重新同步");continue;}
                    File snapshot=new File(row[3]);
                    if(!SnapshotQueueGate.matchesCurrent(snapshot,new File(CloudPaths.saves(row[1]),row[2]),row[2])){queueState(row[0],"STALE","当前存档已变化或删除；旧快照保留，禁止自动回写旧版本");continue;}
                    Result result=core(row[1]).syncSnapshot(row[2],snapshot,row[0],sequence,ConflictPolicy.ABORT,remote());String state="CONFLICT".equals(result.status.toString())?"CONFLICT":"DONE";queueState(row[0],state,result.message);}
                catch(Exception e){queueState(row[0],"ERROR",e.getMessage());throw e;}}
        }finally{busy=false;event();}
    }
    void queueState(String id,String state,String message){ContentValues v=new ContentValues();v.put("state",state);v.put("error",message==null?"":message);synchronized(db){db.update("snapshots",v,"id=?",new String[]{id});}}
    void handle(Bundle args,Messenger reply){handle(args,reply,()->true,Runnable::run,()->{});}
    void handle(Bundle args,Messenger reply,java.util.function.BooleanSupplier admission,java.util.function.Consumer<Runnable> authenticationStart,Runnable completed){
        final Bundle request=args==null?new Bundle():new Bundle(args);String op=request.getString("op","status");
        if("subscribe".equals(op)){observe(reply);network.publishPendingLoginState();return;}
        if("unsubscribe".equals(op)){unobserve(reply);CloudIpc.send(reply,CloudIpc.RESPONSE,responseContext(CloudIpc.result(op,"OK","已取消状态订阅"),request));return;}
        if("status".equals(op)){Bundle answer;try{requireExpectedAccount(request);answer=status();}catch(IOException e){answer=CloudIpc.result(op,"ERROR",e.getMessage());}CloudIpc.send(reply,CloudIpc.RESPONSE,responseContext(answer,request));return;}
        work.execute(()->{try{Bundle answer;try{if(!admission.getAsBoolean())throw new IOException("Steam 登录请求已取消或过期，请重新点击登录");answer=execute(op,request,authenticationStart);}catch(Exception e){String message=e.getMessage()==null?e.getClass().getSimpleName():e.getMessage();answer=CloudIpc.result(op,"ERROR",message);if(!(e instanceof AccountContextException)){note=message;schedule(context,false);}}CloudIpc.send(reply,CloudIpc.RESPONSE,responseContext(answer,request));event();}finally{completed.run();}});
    }
    private Bundle execute(String op,Bundle b)throws Exception {return execute(op,b,Runnable::run);}
    private Bundle execute(String op,Bundle b,java.util.function.Consumer<Runnable> authenticationStart)throws Exception {
        requireExpectedAccount(b);
        if("scheduleRetry".equals(op)){boolean periodic=schedule(context,true),once=schedule(context,false);return CloudIpc.result(op,periodic&&once?"OK":"ERROR",schedulerStatus(context));}
        if("login".equals(op)||"qr".equals(op)||"guard".equals(op)||"approve".equals(op)||"logout".equals(op)){
            String loginMethod="approve";if("login".equals(op)){if(b.containsKey("loginMethod"))loginMethod=b.getString("loginMethod");if(!"approve".equals(loginMethod)&&!"guard".equals(loginMethod))return CloudIpc.result(op,"ERROR","不支持的 Steam 登录验证方式，请重新选择 Approve 或 Guard");}
            FileLock lock=idleLock();try{for(String platform:new String[]{"desktop","mobile"})recoverAllScopes(platform);
                final String selectedMethod=loginMethod;
                if("login".equals(op))authenticationStart.accept(()->network.login(b.getString("username",""),b.getString("password",""),selectedMethod));
                if("qr".equals(op))authenticationStart.accept(()->{if(b.getBoolean("refresh",false))network.refreshLoginQr();else network.loginQr();});
                if("guard".equals(op)&&!network.submitGuard(b.getString("code","")))return CloudIpc.result(op,"ERROR","当前没有等待提交的 Steam Guard 验证码，请查看最新登录状态或重新登录");
                if("approve".equals(op)&&!network.approveDevice(b.getBoolean("useCode",false)))return CloudIpc.result(op,"ERROR",b.getBoolean("useCode",false)?"当前无法切换 Steam Guard 验证码，请查看最新登录状态或重新登录":"当前没有等待手机确认的 Steam 登录，请查看最新登录状态或重新登录");if("logout".equals(op))network.logout();
            }finally{CloudPaths.unlock(lock);}
            return CloudIpc.result(op,"OK","请求已提交，请查看登录状态");
        }
        if("bind".equals(op)){FileLock lock=idleLock();try{if(!network.isAuthenticated())throw new IOException("请先等待登录完成");String id=network.getSteamId();String expected=b.getString("steamId");if(!account(id)||!Objects.equals(id,expected))throw new IOException("账号已变化，请重新确认");
                for(String platform:new String[]{"desktop","mobile"})recoverAllScopes(platform);
                SharedPreferences p=context.getSharedPreferences("cloud-binding",0);if(!p.edit().putString("steamId",id).putLong("generation",p.getLong("generation",0)+1).commit())throw new IOException("无法持久保存账号绑定");for(String platform:new String[]{"desktop","mobile"})CloudPaths.context(context,platform);
            }finally{CloudPaths.unlock(lock);}
            return CloudIpc.result(op,"OK","已确认账号绑定。其他账号的基线和任务保持隔离。");}
        if("adopt".equals(op)){FileLock lock=idleLock();try{requireBound();for(String platform:new String[]{"desktop","mobile"})recoverAllScopes(platform);ingest();ContentValues values=new ContentValues();values.put("account",bound());values.put("generation",context.getSharedPreferences("cloud-binding",0).getLong("generation",0));values.put("state","PENDING");synchronized(db){db.update("snapshots",values,"account=? AND state=?",new String[]{"unbound","UNBOUND"});}}finally{CloudPaths.unlock(lock);}schedule(context,false);return CloudIpc.result(op,"OK","已将未绑定离线快照归属当前账号");}
        if("wake".equals(op)){ingest();schedule(context,false);return CloudIpc.result(op,"OK","已持久保留快照任务");}
        if("retry".equals(op)){drain();return CloudIpc.result(op,"OK","已重试待同步快照。冲突任务需先人工解决。");}
        if("saveDetails".equals(op))return saveDetails(b);
        String platform=b.getString("platform","desktop");CloudPaths.saves(platform);
        if("claim".equals(op)){FileLock lock=idleLock();try{requireBound();String id=network.getSteamId();if(!account(id)||!Objects.equals(id,b.getString("steamId")))throw new IOException("账号已变化，请重新确认本地存档归属");recoverAllScopes(platform);setLiveOwner(platform,id);CloudPaths.context(context,platform);}finally{CloudPaths.unlock(lock);}return CloudIpc.result(op,"OK","已明确确认当前平台本地存档属于绑定账号；历史快照及旧账号任务未转移");}
        if("import".equals(op)){FileLock lock=CloudPaths.lock(context);if(lock==null)throw new IOException("游戏运行中禁止导入");try{recoverAllScopes(platform);CloudPaths.importOriginal(platform);setLiveOwner(platform,"unbound");}finally{CloudPaths.unlock(lock);}return CloudIpc.result(op,"OK","原 Saves 已按标准文件复制，原文件未修改；同步前请确认本地存档归属");}
        if("backups".equals(op)){requireLocalAccount();FileLock lock=CloudPaths.lock(context);if(lock==null)throw new IOException("游戏运行中禁止检查或恢复备份");try{recoverAllScopes(platform);Bundle out=CloudIpc.result(op,"OK","此账号的本地农场备份，离线可用");String f=b.getString("farm","");if(f.isEmpty()){out.putStringArrayList("farms",new ArrayList<>(core(platform).listFarmNames()));out.putString("message","请先选择本地农场，再打开备份与恢复");}else out.putStringArrayList("backups",new ArrayList<>(core(platform).listBackups(f)));return out;}finally{CloudPaths.unlock(lock);}}
        if("preflight".equals(op)||"list".equals(op)||"sync".equals(op)||"restore".equals(op)){
            if("list".equals(op))return listFarms(platform);
            FileLock lock="preflight".equals(op)?CloudPaths.preflightLock(context,b.getString("launchTicket","")):CloudPaths.lock(context);if(lock==null)throw new IOException("游戏运行中或正在启动，禁止下载或恢复存档");busy=true;event();
            try{recoverAllScopes(platform);
                if("restore".equals(op)){requireLocalAccount();requireLiveOwner(platform);ingest();String f=b.getString("farm","");long fence=sourceFence(platform,f);Result restored=core(platform).restoreBackup(f,b.getString("backupId",""),fence);markReconciled(platform,Collections.singleton(f));return CloudIpc.result(op,"OK",restored.message);}
                if(account(bound()))requireLiveOwner(platform);
                if("preflight".equals(op))CloudPaths.context(context,platform);
                if(!boundSession()){if("preflight".equals(op))return CloudIpc.result(op,network.isAuthenticated()?"BIND_REQUIRED":"OFFLINE",network.isAuthenticated()?"请先确认当前Steam账号绑定":"云账号尚未连接；目录事务已恢复，未执行远端比较");requireBound();}
                if("preflight".equals(op)&&!connected())return CloudIpc.result(op,"OFFLINE","当前没有可用网络；目录事务已恢复，未执行远端比较");
                ingest();RemoteStore remote=remote();Set<String> names="preflight".equals(op)?farms(platform,remote):Collections.singleton(b.getString("farm",""));
                ConflictPolicy policy=ConflictPolicy.valueOf(b.getString("policy","ABORT"));StringBuilder log=new StringBuilder();boolean conflict=false;
                for(String f:names){if(!safe(f))throw new IOException("农场目录非法");Result r=core(platform).syncFarm(f,policy,remote,sourceFence(platform,f));log.append(f).append("：").append(r.status).append("\n");if("CONFLICT".equals(r.status.toString()))conflict=true;else markReconciled(platform,Collections.singleton(f));}
                return CloudIpc.result(op,conflict?"CONFLICT":"preflight".equals(op)?"OK":"SYNCED",log.length()==0?"暂无标准存档":log.toString());
            }catch(OfflineException e){if("preflight".equals(op))return CloudIpc.result(op,"OFFLINE",e.getMessage());throw e;}
            finally{busy=false;CloudPaths.unlock(lock);schedule(context,false);}
        }
        throw new IOException("不支持的云操作");
    }
    /** Viewing never calls sync/recovery/import and never changes live save bytes or a baseline. */
    private Bundle saveDetails(Bundle request){
        FileLock lock=null;boolean viewing=false;
        try{
            String platform=request.getString("platform","desktop"),farm=request.getString("farm",""),source=request.getString("source","local");
            if(!safe(farm))throw new IOException("请先选择一个有效存档");
            if(!"local".equals(source)&&!"cloud".equals(source))throw new IOException("请选择查看本地存档或云端存档");
            File saves=new File(CloudPaths.platform(platform),"SavesCloud");
            lock=CloudPaths.lock(context);if(lock==null)throw new IOException("请先退出游戏，再查看存档内容");
            busy=true;viewing=true;event();SaveDetailsParser.Data data;
            if("cloud".equals(source)){requireBound();if(!connected())throw new IOException("当前没有网络，请联网后查看云端存档");data=SaveDetailsReader.cloud(remote(),farm);}
            else data=SaveDetailsReader.local(saves,farm);
            Bundle out=CloudIpc.result("saveDetails","OK","只读查看，不会修改或同步存档");
            out.putString("detailsSource",source);out.putString("detailsTitle",data.title);
            ArrayList<Bundle> sections=new ArrayList<>();
            for(SaveDetailsParser.Section section:data.sections){Bundle item=new Bundle();item.putString("key",section.key);item.putString("title",section.title);item.putBoolean("truncated",section.truncated);ArrayList<Bundle> rows=new ArrayList<>();for(SaveDetailsParser.Row row:section.rows){Bundle value=new Bundle();value.putString("label",row.label);value.putString("value",row.value);rows.add(value);}item.putParcelableArrayList("rows",rows);sections.add(item);}
            out.putParcelableArrayList("sections",sections);return out;
        }catch(Exception error){String message=error.getMessage();if(message==null||message.isEmpty()||message.charAt(0)<128)message="暂时无法读取存档，请检查文件和网络后重试";return CloudIpc.result("saveDetails","ERROR",message);}
        finally{if(viewing)busy=false;CloudPaths.unlock(lock);}
    }
    private void markReconciled(String platform,Collection<String> farms){ContentValues done=new ContentValues();done.put("state","DONE");done.put("error","由已完成的本地同步或恢复取代");synchronized(db){for(String farm:farms)db.update("snapshots",done,"account=? AND platform=? AND farm=? AND state!='UNBOUND'",new String[]{bound(),platform,farm});}}
    private long sourceFence(String platform,String farm)throws IOException {synchronized(db){try(Cursor c=db.rawQuery("SELECT COALESCE(MAX(sequence),0) FROM snapshots WHERE account=? AND platform=? AND farm=?",new String[]{bound(),platform,farm})){if(!c.moveToFirst())throw new IOException("无法读取持久快照水位");return c.getLong(0);}}}
}
