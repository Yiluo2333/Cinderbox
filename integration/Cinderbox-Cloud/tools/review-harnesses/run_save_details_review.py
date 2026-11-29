"""Exercise production save-details IPC/parser/reader; fake Android/Steam, no accounts."""
from pathlib import Path
import argparse
import ast
import hashlib
import json
import subprocess

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'cloud-android/src').is_dir())
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', type=Path)
args = parser.parse_args()
BASE = ROOT / 'build/review-harnesses/save-details'
SRC, OUT = BASE / 'src', BASE / 'classes'
fixture = Path(__file__).with_name('run_runtime_review.py')
ipc_fixture = Path(__file__).with_name('run_ipc_review.py')
tree = ast.parse(fixture.read_text(encoding='utf-8-sig'))
files = ast.literal_eval(next(n.value for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'files' for t in n.targets)))
tree = ast.parse(ipc_fixture.read_text(encoding='utf-8-sig'))
patches = ast.literal_eval(next(n.value.args[0] for n in tree.body if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute) and isinstance(n.value.func.value, ast.Name) and n.value.func.value.id == 'files' and n.value.func.attr == 'update'))
files.update(patches)
for name in ('com/sync/cinderbox/cloud/RuntimeReviewTest.java', 'com/sync/cinderbox/cloud/IpcReviewTest.java', 'com/sync/cinderbox/cloud/CloudIpc.java'):
    files.pop(name, None)
files.update({
'android/app/job/JobScheduler.java': '''package android.app.job; public class JobScheduler {public static final int RESULT_SUCCESS=1,RESULT_FAILURE=0;public static int calls;public int schedule(JobInfo i){calls++;return RESULT_SUCCESS;}}''',
'com/sync/cinderbox/cloud/network/NetworkFacade.java': r'''package com.sync.cinderbox.cloud.network;
import java.io.*;import java.util.*;import java.security.*;import android.content.Context;import com.sync.cinderbox.cloud.core.*;
public class NetworkFacade {
 public interface Listener {void onState(String s,String m);void onAuth(String i,String n);void onGuard(String k,String d);void onQr(String u);void onError(String c,String m);}
 public final Listener listener;public final Map<String,byte[]> data=new TreeMap<>();public boolean authenticated,corrupt;public String id;public int lists,downloads,uploads,authCalls;
 public NetworkFacade(Context c,File f,Listener l){listener=l;}public void publishPendingLoginState(){}public void restoreSession(){}public boolean isAuthenticated(){return authenticated;}public String getSteamId(){return authenticated?id:null;}public void login(String u,String p,String m){authCalls++;}public void loginQr(){authCalls++;}public void refreshLoginQr(){authCalls++;}public boolean submitGuard(String s){authCalls++;return false;}public boolean approveDevice(boolean c){authCalls++;return false;}public void logout(){authCalls++;authenticated=false;}
 public RemoteStore asRemoteStore(){final String expected=id;return new RemoteStore(){void check()throws Exception{if(!authenticated||!Objects.equals(expected,id))throw new IllegalStateException("Steam session identity changed or disconnected");}public Map<String,RemoteFile> list()throws Exception{lists++;check();Map<String,RemoteFile> result=new TreeMap<>();for(Map.Entry<String,byte[]> e:data.entrySet()){StringBuilder s=new StringBuilder();for(byte b:MessageDigest.getInstance("SHA-1").digest(e.getValue()))s.append(String.format(Locale.ROOT,"%02x",b&255));result.put(e.getKey(),new RemoteFile(e.getKey(),s.toString(),e.getValue().length,0));}return result;}public byte[] download(String path)throws Exception{downloads++;check();byte[] result=data.get(path).clone();if(corrupt)result[0]^=1;return result;}public void upload(String path,byte[] b){uploads++;throw new AssertionError("Viewing attempted cloud upload");}};}
}''',
'com/sync/cinderbox/cloud/SaveDetailsIpcTest.java': r'''package com.sync.cinderbox.cloud;
import android.content.*;import android.os.*;import android.app.job.JobScheduler;import java.io.*;import java.nio.charset.StandardCharsets;import java.nio.file.*;import java.nio.channels.FileLock;import java.lang.reflect.*;import java.util.*;import java.util.concurrent.*;import com.sync.cinderbox.cloud.core.*;
@SuppressWarnings("unchecked") public final class SaveDetailsIpcTest {
 static final String A="76561198000000001",B="76561198000000002",F="Viewer_123";static final byte[] XML="<SaveGame><player><name>测试农夫</name><farmName>测试农场</farmName><money>123</money></player></SaveGame>".getBytes(StandardCharsets.UTF_8);static int checks;
 static void check(boolean b,String m){checks++;if(!b)throw new AssertionError(m);}static void eq(Object a,Object b,String m){check(Objects.equals(a,b),m+" actual="+a+" expected="+b);}
 static class Fixture implements AutoCloseable {final Context c=new Context();final CloudRuntime r;final File saves;final int scheduler;Fixture(boolean bound)throws Exception{CloudPaths.root=Files.createTempDirectory("viewer-ipc-fake-").toFile();Constructor<CloudRuntime> ctor=CloudRuntime.class.getDeclaredConstructor(Context.class);ctor.setAccessible(true);r=ctor.newInstance(c);if(bound){c.prefs.map.put("steamId",A);r.network.authenticated=true;r.network.id=A;}saves=CloudPaths.saves("desktop");r.note="HEALTHY_SYNTHETIC_SESSION";scheduler=JobScheduler.calls;}public void close()throws Exception{r.work.shutdownNow();r.work.awaitTermination(5,TimeUnit.SECONDS);try(java.util.stream.Stream<Path> walk=Files.walk(CloudPaths.root.toPath())){List<Path> all=new ArrayList<>();walk.forEach(all::add);all.sort(Comparator.reverseOrder());for(Path p:all)Files.deleteIfExists(p);}}}
 static Bundle request(String source){Bundle b=new Bundle();b.putString("op","saveDetails");b.putString("platform","desktop");b.putString("farm",F);b.putString("source",source);b.putLong("requestId",4294967319L);return b;}
 static Bundle call(Fixture f,Bundle b)throws Exception{Messenger reply=new Messenger();f.r.handle(b,reply);Message message=reply.receive();check(message!=null,"response delivered");eq(message.what,CloudIpc.RESPONSE,"response route");return message.getData();}
 static void local(Fixture f)throws Exception{File farm=new File(f.saves,F);farm.mkdirs();Files.write(new File(farm,F).toPath(),XML);Files.write(new File(farm,"SaveGameInfo").toPath(),"<Farmer/>".getBytes(StandardCharsets.UTF_8));}
 static void noWrites(Fixture f)throws Exception{eq(f.r.db.updates,0,"queue not updated");eq(f.r.db.inserts,0,"queue not inserted");eq(f.r.network.uploads,0,"remote not uploaded");eq(f.r.network.authCalls,0,"view never authenticates");eq(JobScheduler.calls,f.scheduler,"view never schedules synchronization");eq(f.r.note,"HEALTHY_SYNTHETIC_SESSION","view/error leaves session note intact");check(!new File(CloudPaths.state(f.c),"sync").exists(),"view creates no sync baseline/backups");check(!f.r.busy,"view always releases busy state");}
 static void context(Bundle b,String owner){eq(b.getString("op"),"saveDetails","operation context");eq(b.getLong("requestId",0),4294967319L,"64-bit request id");eq(b.getString("account"),owner,"account context");eq(b.getString("platform"),"desktop","platform context");eq(b.getString("farm"),F,"farm context");}
 public static void main(String[] ignored)throws Exception{
  try(Fixture f=new Fixture(false)){local(f);File main=new File(new File(f.saves,F),F);long mtime=main.lastModified();Bundle out=call(f,request("local"));eq(out.getString("status"),"OK","signed-out local view works");context(out,"unbound");eq(out.getString("detailsSource"),"local","local source explicit");eq(out.getString("detailsTitle"),"测试农场","real parser title");ArrayList<Bundle> sections=(ArrayList<Bundle>)out.get("sections");eq(sections.size(),8,"all categories delivered");Bundle farmer=sections.get(0);eq(farmer.getString("key"),"farmer","section key");ArrayList<Bundle> rows=(ArrayList<Bundle>)farmer.get("rows");eq(rows.get(0).getString("value"),"测试农夫","actual parsed row");eq(main.lastModified(),mtime,"view keeps save mtime");check(Arrays.equals(Files.readAllBytes(main.toPath()),XML),"view keeps save bytes");eq(f.r.network.lists,0,"local view never reads network");noWrites(f);}
  try(Fixture f=new Fixture(true)){String path=CloudSyncCore.NEW_FARM_PREFIX+F+"/"+F;f.r.network.data.put(path,XML);Bundle out=call(f,request("cloud"));eq(out.getString("status"),"OK","cloud view works");context(out,A);eq(out.getString("detailsSource"),"cloud","cloud source explicit");eq(out.getString("detailsTitle"),"测试农场","actual cloud parser");eq(f.r.network.lists,1,"single manifest read");eq(f.r.network.downloads,1,"single read-only download");check(!new File(f.saves,F).exists(),"view never downloads into live SavesCloud");noWrites(f);f.r.network.corrupt=true;out=call(f,request("cloud"));eq(out.getString("status"),"ERROR","corrupt bytes rejected");check(out.getString("message").contains("校验失败"),"plain checksum error");noWrites(f);}
  try(Fixture f=new Fixture(false)){Bundle out=call(f,request("cloud"));eq(out.getString("status"),"ERROR","signed-out cloud rejected");eq(f.r.network.lists,0,"rejected cloud reads no network");noWrites(f);}
  try(Fixture f=new Fixture(true)){f.c.cm.connected=false;Bundle out=call(f,request("cloud"));eq(out.getString("status"),"ERROR","offline cloud rejected");check(out.getString("message").contains("没有网络"),"plain offline instruction");eq(f.r.network.lists,0,"offline view reads no network");noWrites(f);}
  try(Fixture f=new Fixture(true)){local(f);for(String invalid:new String[]{"invalid","","LOCAL"}){Bundle b=request(invalid);Bundle out=call(f,b);eq(out.getString("status"),"ERROR","invalid source rejected");noWrites(f);}Bundle b=request("local");b.putString("farm","../"+F);eq(call(f,b).getString("status"),"ERROR","traversal rejected");noWrites(f);b=request("local");b.putString("platform","invalid");eq(call(f,b).getString("status"),"ERROR","invalid platform rejected");noWrites(f);b=request("local");b.putString("expectedAccount",B);eq(call(f,b).getString("status"),"ERROR","stale account rejected");noWrites(f);}
  try(Fixture f=new Fixture(false)){local(f);FileLock lock=CloudPaths.lock(f.c);try{Bundle out=call(f,request("local"));eq(out.getString("status"),"ERROR","game lock blocks reading inconsistent save");check(out.getString("message").contains("退出游戏"),"plain game lock instruction");}finally{CloudPaths.unlock(lock);}noWrites(f);eq(call(f,request("local")).getString("status"),"OK","local view succeeds after game exits");noWrites(f);}
  System.out.println("Save-details IPC passed: "+checks+" assertions; actual Runtime/IPC/parser/reader; fake Android/Steam and temporary files only");
 }
}'''
})
for name, source in files.items():
    target = SRC / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding='utf8')
OUT.mkdir(parents=True, exist_ok=True)
production = [ROOT / 'cloud-android/src/com/sync/cinderbox/cloud' / name for name in ('CloudRuntime.java', 'CloudIpc.java', 'SnapshotQueueGate.java')]
core = sorted((ROOT / 'cloud-core/src/main/java').rglob('*.java'))
sources = list(SRC.rglob('*.java')) + core + production
jdk = ROOT.parent / '.tools/jdk-17.0.21.1+2/bin'
compiled = subprocess.run([str(jdk/'javac.exe'), '--release', '11', '-encoding', 'UTF-8', '-d', str(OUT), *map(str, sources)], capture_output=True, text=True, encoding='utf8', errors='replace')
result = compiled if compiled.returncode else subprocess.run([str(jdk/'java.exe'), '-Dfile.encoding=UTF-8', '-cp', str(OUT), 'com.sync.cinderbox.cloud.SaveDetailsIpcTest'], capture_output=True, text=True, encoding='utf8', errors='replace', timeout=90)
report = {'passed': result.returncode == 0, 'compile_exit': compiled.returncode, 'exit_code': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr, 'real_account_used': False, 'device_used': False, 'http': False, 'actual_runtime_parser_reader': True, 'source_sha256': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in production + core}, 'harness_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'fixture_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (fixture,ipc_fixture)}}
path = args.output or BASE/'result.json'
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
print(result.stdout); print(result.stderr); print('Evidence:', path)
raise SystemExit(result.returncode)
