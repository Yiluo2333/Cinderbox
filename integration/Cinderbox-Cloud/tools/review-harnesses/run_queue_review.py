"""Run production queue gates against fake Android/Steam and temporary saves only."""
from pathlib import Path
import ast, subprocess, json, argparse, hashlib, sqlite3, re

ROOT=next(p for p in Path(__file__).resolve().parents if (p/'cloud-android/src').is_dir())
parser=argparse.ArgumentParser();parser.add_argument('--label',default='fixed');parser.add_argument('--output',type=Path,help='Write this run result JSON to a separate evidence path.');args=parser.parse_args()
BASE=ROOT/'build/review-harnesses/queue';SRC=BASE/'src';OUT=BASE/'classes'
tree=ast.parse((Path(__file__).with_name('run_runtime_review.py')).read_text(encoding='utf-8-sig'))
files=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='files' for t in n.targets)))
files.pop('com/sync/cinderbox/cloud/RuntimeReviewTest.java')
files['android/database/Cursor.java']='''package android.database; public class Cursor implements AutoCloseable {final String[][] rows;int at=-1;public Cursor(String[][] r){rows=r;}public Cursor(){this(new String[0][]);}public boolean moveToNext(){return ++at<rows.length;}public boolean moveToFirst(){at=0;return rows.length>0;}public String getString(int n){return rows[at][n];}public int getInt(int n){return (int)getLong(n);}public long getLong(int n){return Long.parseLong(rows[at][n]);}public void close(){}}'''
files['android/database/sqlite/SQLiteDatabase.java']='''package android.database.sqlite;
import android.database.Cursor;import android.content.ContentValues;import java.util.*;
public class SQLiteDatabase {
 public final List<Map<String,String>> rows=new ArrayList<>();public int updates;public long sequence;
 public void execSQL(String sql){}public void beginTransaction(){}public void setTransactionSuccessful(){}public void endTransaction(){}
 public Cursor rawQuery(String sql,String[] a){
  if(sql.contains("MAX(sequence)")){long max=0;for(Map<String,String> r:rows)if(a==null||(r.get("account").equals(a[0])&&r.get("platform").equals(a[1])&&r.get("farm").equals(a[2])))max=Math.max(max,Long.parseLong(r.get("sequence")));return new Cursor(new String[][]{{Long.toString(max)}});}
  if(sql.startsWith("SELECT state"))return new Cursor();
  String fields=sql.substring(7,sql.indexOf(" FROM"));List<String[]> out=new ArrayList<>();
  for(Map<String,String> r:rows){if(sql.contains("account=?")&&!Objects.equals(r.get("account"),a[0]))continue;if(sql.contains("state IN")&&!Arrays.asList("PENDING","ERROR").contains(r.get("state")))continue;
   if(sql.contains("id=?")&&!Objects.equals(r.get("id"),a[0]))continue;
   String[] cols=fields.split(",");String[] result=new String[cols.length];for(int i=0;i<cols.length;i++)result[i]=r.get(cols[i].trim());out.add(result);
  }return new Cursor(out.toArray(new String[0][]));
 }
 public long insertOrThrow(String t,String n,ContentValues v){return ++sequence;}
 public int update(String t,ContentValues v,String q,String[] a){updates++;for(Map<String,String> r:rows){if(q.equals("id=?")&&!r.get("id").equals(a[0]))continue;if(q.startsWith("account=?"))continue;for(Map.Entry<String,Object> e:v.entrySet())r.put(e.getKey(),String.valueOf(e.getValue()));}return 1;}
}'''
files['com/sync/cinderbox/cloud/network/NetworkFacade.java']='''package com.sync.cinderbox.cloud.network;
import java.io.*;import java.util.*;import android.content.Context;import com.sync.cinderbox.cloud.core.*;
public class NetworkFacade {
 public interface Listener {void onState(String s,String m);void onAuth(String i,String n);void onGuard(String k,String d);void onQr(String u);void onError(String c,String m);}
 public boolean authenticated;public String id;public int remoteCalls,authCalls;public final Map<String,byte[]> data=new TreeMap<>();public Exception failure;
 public NetworkFacade(Context c,File f,Listener l){}public void publishPendingLoginState(){}public void restoreSession(){}public boolean isAuthenticated(){return authenticated;}public String getSteamId(){return authenticated?id:null;}
 public void login(String u,String p){login(u,p,"approve");}public void login(String u,String p,String m){}public void loginQr(){}public void refreshLoginQr(){}public boolean submitGuard(String c){return true;}public boolean approveDevice(boolean b){return true;}public void logout(){authenticated=false;}
 public RemoteStore asRemoteStore(){return new RemoteStore(){
  public Map<String,RemoteFile> list()throws Exception{remoteCalls++;Map<String,RemoteFile> out=new TreeMap<>();for(Map.Entry<String,byte[]> e:data.entrySet()){StringBuilder hash=new StringBuilder();for(byte b:java.security.MessageDigest.getInstance("SHA-1").digest(e.getValue()))hash.append(String.format("%02x",b&255));out.put(e.getKey(),new RemoteFile(e.getKey(),hash.toString(),e.getValue().length,0));}return out;}
  public byte[] download(String p){remoteCalls++;return data.get(p).clone();}public void upload(String p,byte[] b){remoteCalls++;data.put(p,b.clone());}
 };}
}'''
files['com/sync/cinderbox/cloud/QueueReviewTest.java']=r'''package com.sync.cinderbox.cloud;
import android.content.*;import java.io.*;import java.nio.file.*;import java.lang.reflect.*;import java.util.*;
public final class QueueReviewTest {
 static final String A="76561198000000001",F="Farm_1";static int checks;static CloudRuntime runtime;static Context context;
 static void check(boolean b,String s){checks++;if(!b)throw new AssertionError(s);}
 static void setup()throws Exception{CloudPaths.root=Files.createTempDirectory("queue-review-").toFile();context=new Context();context.prefs.map.put("steamId",A);context.prefs.map.put("liveOwner-desktop",A);context.prefs.map.put("generation",2L);Constructor<CloudRuntime> c=CloudRuntime.class.getDeclaredConstructor(Context.class);c.setAccessible(true);runtime=c.newInstance(context);runtime.network.id=A;runtime.network.authenticated=true;}
 static void farm(File d,String value)throws Exception{Files.createDirectories(d.toPath());Files.writeString(new File(d,F).toPath(),"<SaveGame>"+value+"</SaveGame>");Files.writeString(new File(d,"SaveGameInfo").toPath(),"<Farmer>"+value+"</Farmer>");}
 static Map<String,String> row(File folder,long generation){Map<String,String> r=new HashMap<>();r.put("id","desktop:stable-snapshot");r.put("platform","desktop");r.put("farm",F);r.put("path",folder.getPath());r.put("account",A);r.put("generation",Long.toString(generation));r.put("sequence","17");r.put("state","PENDING");runtime.db.rows.add(r);return r;}
 static void drain(){try{runtime.drain();}catch(Exception e){System.out.println("drain result: "+e);}}
 public static void main(String[] args)throws Exception{
  setup();File live=new File(CloudPaths.saves("desktop"),F),snapshot=new File(CloudPaths.root,"snapshot");farm(live,"same");farm(snapshot,"same");Map<String,String> r=row(snapshot,1);drain();check(runtime.network.remoteCalls==0,"stale binding generation must never reach Steam");check("STALE".equals(r.get("state")),"stale binding retained explicitly");check(Files.readString(new File(snapshot,F).toPath()).contains("same"),"stale bytes retained");
  setup();live=new File(CloudPaths.saves("desktop"),F);snapshot=new File(CloudPaths.root,"snapshot");farm(live,"new-live");farm(snapshot,"old-queue");r=row(snapshot,2);drain();check(runtime.network.remoteCalls==0,"older late-ingested snapshot cannot roll back current live content");check("STALE".equals(r.get("state")),"different live content retained for manual comparison");
  setup();snapshot=new File(CloudPaths.root,"snapshot");farm(snapshot,"deleted-live");r=row(snapshot,2);drain();check(runtime.network.remoteCalls==0,"deleted farm never recreated by an old automatic queue");check("STALE".equals(r.get("state")),"missing live farm is stale");
  setup();live=new File(CloudPaths.saves("desktop"),F);snapshot=new File(CloudPaths.root,"snapshot");farm(live,"current");farm(snapshot,"current");r=row(snapshot,2);drain();check("DONE".equals(r.get("state")),"current matching snapshot delivered");check(runtime.network.data.size()==2,"standard bytes reached fake cloud");int calls=runtime.network.remoteCalls;r.put("state","PENDING");drain();check("DONE".equals(r.get("state")),"SQLite completion loss reuses reconciled source");check(runtime.network.remoteCalls==calls,"replayed SQLite source never contacts cloud");
  setup();live=new File(CloudPaths.saves("desktop"),F);snapshot=new File(CloudPaths.root,"snapshot");farm(live,"manual");farm(snapshot,"manual");r=row(snapshot,2);android.os.Bundle b=new android.os.Bundle();b.putString("platform","desktop");b.putString("farm",F);Method execute=CloudRuntime.class.getDeclaredMethod("execute",String.class,android.os.Bundle.class);execute.setAccessible(true);execute.invoke(runtime,"sync",b);calls=runtime.network.remoteCalls;r.put("state","PENDING");drain();check("DONE".equals(r.get("state")),"manual success source fence survives SQLite replay");check(runtime.network.remoteCalls==calls,"offline/manual sync fences previously unseen SQLite source");
  com.sync.cinderbox.cloud.core.CloudSyncCore core=new com.sync.cinderbox.cloud.core.CloudSyncCore(new File(CloudPaths.state(context),"sync"),CloudPaths.saves("desktop"),A,"desktop");b.putString("backupId",core.listBackups(F).get(0));execute.invoke(runtime,"restore",b);calls=runtime.network.remoteCalls;r.put("state","PENDING");drain();check("DONE".equals(r.get("state")),"successful restore fences SQLite replay");check(runtime.network.remoteCalls==calls,"restore tombstone blocks old source before Steam");
  Files.writeString(new File(live,"QuickSave").toPath(),"private");check(SnapshotQueueGate.matchesCurrent(snapshot,live,F),"QuickSave is excluded from automatic gate");Files.writeString(new File(live,F+"_old").toPath(),"<SaveGame>old</SaveGame>");check(!SnapshotQueueGate.matchesCurrent(snapshot,live,F),"old standard file participates in queue comparison");
  Files.delete(new File(live,F+"_old").toPath());Files.delete(new File(live,"SaveGameInfo").toPath());try{SnapshotQueueGate.matchesCurrent(snapshot,live,F);throw new AssertionError("partial live save accepted");}catch(IOException expected){checks++;}
  System.out.println("Queue review passed: "+checks+" assertions; fake Android/Steam, fresh temporary files only");
 }
}'''
for name,source in files.items():
    target=SRC/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(source,encoding='utf-8')
OUT.mkdir(parents=True,exist_ok=True)
jdk=ROOT.parent/'.tools/jdk-17.0.21.1+2/bin'
production=[ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudRuntime.java']
gate=ROOT/'cloud-android/src/com/sync/cinderbox/cloud/SnapshotQueueGate.java'
if gate.exists():production.append(gate)
sources=list(SRC.rglob('*.java'))+list((ROOT/'cloud-core/src/main/java').rglob('*.java'))+production
compile=subprocess.run([str(jdk/'javac.exe'),'--release','11','-encoding','UTF-8','-d',str(OUT),*[str(p) for p in sources]],text=True,encoding='utf-8',errors='replace',capture_output=True)
result=compile if compile.returncode else subprocess.run([str(jdk/'java.exe'),'-Dfile.encoding=UTF-8','-cp',str(OUT),'com.sync.cinderbox.cloud.QueueReviewTest'],text=True,encoding='utf-8',errors='replace',capture_output=True)
report={'passed':result.returncode==0,'exit_code':result.returncode,'stdout':result.stdout,'stderr':result.stderr,'real_account_used':False,'device_used':False,'runtime_sha256':hashlib.sha256(production[0].read_bytes()).hexdigest(),'source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in production+[Path(__file__).resolve(),Path(__file__).with_name('run_runtime_review.py')]}}
if not result.returncode:
    # Exercise the actual production migration SQL with SQLite, including its AUTOINCREMENT.
    runtime=production[0].read_text(encoding='utf-8')
    section=runtime[runtime.index('public void onUpgrade'):runtime.index('network=new NetworkFacade')]
    sqls=re.findall(r'd\.execSQL\("([^"]+)"\)',section)
    with sqlite3.connect(':memory:') as db:
        db.execute("CREATE TABLE snapshots(id TEXT PRIMARY KEY,platform TEXT NOT NULL,farm TEXT NOT NULL,path TEXT NOT NULL,account TEXT NOT NULL,generation INTEGER NOT NULL,state TEXT NOT NULL,error TEXT NOT NULL DEFAULT '',created INTEGER NOT NULL)")
        db.executemany("INSERT INTO snapshots VALUES(?,?,?,?,?,?,?,?,?)",[(str(i),'desktop','Farm_1','/tmp/fake', '76561198000000001',1,s,'',i) for i,s in enumerate(['DONE','ERROR','PENDING','CONFLICT','UNBOUND'],1)])
        for sql in sqls:db.execute(sql)
        rows=db.execute('SELECT state,sequence FROM snapshots ORDER BY sequence').fetchall()
        assert rows==[('DONE',1),('STALE',2),('STALE',3),('STALE',4),('UNBOUND',5)],rows
        db.execute('DELETE FROM delivery_sequence')
        next_id=db.execute('INSERT INTO delivery_sequence(id) VALUES(NULL)').lastrowid
        assert next_id==6,next_id
        report['production_sqlite_migration']={'passed':True,'legacy_rows_preserved':5,'automatic_legacy_tasks_quarantined':3,'next_sequence_after_delete':next_id}
result_path=args.output or ROOT/'evidence/queue-recovery-review'/(args.label+'.json');result_path.parent.mkdir(parents=True,exist_ok=True)
result_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(result.stdout);print(result.stderr);raise SystemExit(result.returncode)
