from pathlib import Path
import ast, subprocess, json
SCRIPT=Path(__file__).resolve().parent
ROOT=next(p for p in Path(__file__).resolve().parents if (p/'cloud-android/src').is_dir())
BASE=ROOT/'build/review-harnesses/runtime'
parsed=ast.parse((SCRIPT/'run_runtime_review.py').read_text(encoding='utf-8'))
original=ast.literal_eval(next(n.value for n in parsed.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='files' for t in n.targets)))
SRC=BASE/'paths-src'; OUT=BASE/'paths-classes'
files={k:v for k,v in original.items() if k in ['android/content/SharedPreferences.java','org/json/JSONArray.java']}
files.update({
'android/content/Context.java': '''package android.content;import java.io.*;public class Context {final File root;public final SharedPreferences prefs=new SharedPreferences();public final android.content.res.AssetManager assets=new android.content.res.AssetManager();public Context(File root){this.root=root;root.mkdirs();}public File getFilesDir(){return root;}public String getPackageName(){return "com.sync.cinderbox";}public SharedPreferences getSharedPreferences(String name,int mode){return prefs;}public android.content.res.AssetManager getAssets(){return assets;}}''',
'android/content/res/AssetManager.java': '''package android.content.res;import java.io.*;public class AssetManager {public int reads;public InputStream open(String name)throws IOException{reads++;throw new IOException("fake asset access was not expected");}}''',
'android/os/Environment.java': '''package android.os;import java.io.File;public class Environment {public static File root;public static File getExternalStorageDirectory(){return root;}}''',
'org/json/JSONObject.java': '''package org.json;public class JSONObject {public JSONObject(){}public JSONObject(String s){}public JSONObject put(String k,Object v){return this;}public JSONArray getJSONArray(String k){return new JSONArray();}public String getString(String k){return "";}public int getInt(String k){throw new UnsupportedOperationException();}public int length(){throw new UnsupportedOperationException();}public java.util.Iterator<String> keys(){throw new UnsupportedOperationException();}public boolean has(String k){throw new UnsupportedOperationException();}public Object get(String k){throw new UnsupportedOperationException();}}''',
'com/sync/cinderbox/cloud/CloudRuntime.java': '''package com.sync.cinderbox.cloud;final class CloudRuntime {static boolean safe(String s){return s!=null&&s.matches(".+_[0-9]+");}}''',
'com/sync/cinderbox/cloud/PathsReviewTest.java': r'''package com.sync.cinderbox.cloud;
import android.content.Context;import java.io.*;import java.nio.channels.FileLock;import java.nio.file.*;
public final class PathsReviewTest {
 static int checks;static Context c;
 interface Action {void run()throws Exception;}
 static void check(boolean ok,String name){checks++;if(!ok)throw new AssertionError(name);}
 static void denied(Action a,String name)throws Exception{try{a.run();throw new AssertionError(name+" accepted");}catch(IOException expected){checks++;}}
 static void available(String name)throws Exception{FileLock lock=CloudPaths.lock(c);check(lock!=null,name);CloudPaths.unlock(lock);}
 public static void main(String[] args)throws Exception{
  File root=Files.createTempDirectory("cloud-paths-fake-").toFile();c=new Context(new File(root,"private"));android.os.Environment.root=new File(root,"external");
  FileLock transaction=CloudPaths.lock(c);check(transaction!=null,"ordinary transaction acquired");denied(()->CloudPaths.beginLaunch(c),"ordinary transaction blocks launch");CloudPaths.unlock(transaction);available("failed beginLaunch releases launch gate");
  CloudPaths.LaunchLease lease=CloudPaths.beginLaunch(c);check(CloudPaths.claimed(lease),"beginLaunch owns game and gate");check(CloudPaths.lock(c)==null,"launch lease blocks ordinary transactions");denied(()->CloudPaths.beginLaunch(c),"second launch rejected");String ticket=lease.ticket;
  CloudPaths.preparePreflight(lease);check(!CloudPaths.claimed(lease),"prepare releases game claim");check(CloudPaths.lock(c)==null,"prepared lease still blocks ordinary transactions");check(CloudPaths.preflightLock(c,"")==null,"ticketless preflight blocked during lease");denied(()->CloudPaths.preflightLock(c,"invalid"),"invalid ticket rejected");denied(()->CloudPaths.preflightLock(c,"00000000-0000-0000-0000-000000000000"),"wrong valid-shaped ticket rejected");
  denied(()->CloudPaths.installBridge(c,lease),"bridge deployment without setup game lock rejected");check(c.assets.reads==0,"deployment guard runs before any asset read");
  FileLock preflight=CloudPaths.preflightLock(c,ticket);check(preflight!=null,"valid ticket acquires preflight game lock");check(CloudPaths.preflightLock(c,ticket)==null,"parallel preflight cannot share game lock");denied(()->CloudPaths.claimLaunch(lease),"claim blocked while preflight owns game");check(!CloudPaths.claimed(lease),"failed claim does not pretend game ownership");CloudPaths.unlock(preflight);CloudPaths.claimLaunch(lease);check(CloudPaths.claimed(lease),"claim succeeds after preflight releases");check(CloudPaths.preflightLock(c,ticket)==null,"claimed game blocks late preflight");CloudPaths.endLaunch(lease);check(!CloudPaths.claimed(lease),"end clears claim");check(!lease.ticketFile.exists(),"end removes matching ticket");available("end releases both locks");
  denied(()->CloudPaths.preflightLock(c,ticket),"old ticket rejected after lease ended");denied(()->CloudPaths.claimLaunch(lease),"closed lease cannot reclaim");denied(()->CloudPaths.preparePreflight(lease),"closed lease cannot prepare");CloudPaths.endLaunch(lease);available("repeated end is harmless");
  CloudPaths.LaunchLease next=CloudPaths.beginLaunch(c);check(!ticket.equals(next.ticket),"new launch issues new ticket");denied(()->CloudPaths.preflightLock(c,ticket),"old ticket cannot authorize newer lease");CloudPaths.endLaunch(next);available("cancel before prepare releases both locks");
  CloudPaths.LaunchLease prepared=CloudPaths.beginLaunch(c);CloudPaths.preparePreflight(prepared);CloudPaths.endLaunch(prepared);available("cancel after prepare releases lease gate");denied(()->CloudPaths.preflightLock(c,prepared.ticket),"prepared canceled ticket cannot be reused");
  CloudPaths.LaunchLease cancelDuring=CloudPaths.beginLaunch(c);CloudPaths.preparePreflight(cancelDuring);FileLock inFlight=CloudPaths.preflightLock(c,cancelDuring.ticket);check(inFlight!=null,"preflight began before cancel");CloudPaths.endLaunch(cancelDuring);check(CloudPaths.lock(c)==null,"cancel does not release service's in-flight game lock");denied(()->CloudPaths.beginLaunch(c),"new launch waits for canceled in-flight preflight");CloudPaths.unlock(inFlight);available("service completion after cancel releases remaining lock");denied(()->CloudPaths.preflightLock(c,cancelDuring.ticket),"canceled in-flight ticket never revives");
  System.out.println("Paths lease review passed: "+checks+" assertions, actual CloudPaths with fake Android and temporary files only");
 }
}'''
})
for name,source in files.items():
 p=SRC/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(source,encoding='utf-8')
OUT.mkdir(parents=True,exist_ok=True)
jdk=ROOT.parent/'.tools/jdk-17.0.21.1+2/bin'
sources=list(SRC.rglob('*.java'))+[ROOT/'cloud-android/src/com/sync/cinderbox/cloud/CloudPaths.java']
subprocess.run([str(jdk/'javac.exe'),'--release','11','-encoding','UTF-8','-d',str(OUT),*[str(p) for p in sources]],check=True)
result=subprocess.run([str(jdk/'java.exe'),'-Dfile.encoding=UTF-8','-cp',str(OUT),'com.sync.cinderbox.cloud.PathsReviewTest'],text=True,encoding='utf-8',errors='replace',capture_output=True)
print(result.stdout);print(result.stderr)
(BASE/'paths-result.json').write_text(json.dumps({'passed':result.returncode==0,'stdout':result.stdout,'stderr':result.stderr,'real_account_used':False,'device_used':False},ensure_ascii=False,indent=2),encoding='utf-8')
raise SystemExit(result.returncode)
