"""Execute complete production CloudPaths branding migration with temporary files.

Fake Android APIs, pinned reference JSON, no device/account/network login/game.
Symlink execution is reported separately if Windows denies creating links.
"""
from pathlib import Path
import hashlib,json,os,re,subprocess,unittest,urllib.request
ROOT=Path(__file__).resolve().parents[1]
BUILD=ROOT/'build/bridge-branding-validation'
SOURCE=ROOT/'cloud-android/src/com/sync/cinderbox/cloud'
JAVA=ROOT.parent/'.tools/jdk-17.0.21.1+2/bin'
JSON_SHA='3cf6cd6892e32e2b4c1c39e0f52f5248a2f5b37646fdfbb79a66b46b618414ed'
OLD='''{
  "Name": "Cinderbox Cloud Bridge",
  "Author": "Cinderbox Cloud",
  "Version": "0.1.0",
  "Description": "Publishes isolated, account-bound save snapshots for Cinderbox Cloud.",
  "UniqueID": "Cinderbox.CloudBridge",
  "EntryDll": "Cinderbox.CloudBridge.dll",
  "MinimumApiVersion": "4.5.2",
  "UpdateKeys": []
}
'''.encode('utf8')
STUBS={
'android/content/Context.java':'''package android.content;import java.io.*;import android.content.res.AssetManager;public class Context {public File files;public AssetManager assets;public String pkg="com.sync.cinderbox";public String getPackageName(){return pkg;}public File getFilesDir(){return files;}public AssetManager getAssets(){return assets;}public SharedPreferences getSharedPreferences(String n,int m){throw new AssertionError("must not read preferences");}}''',
'android/content/SharedPreferences.java':'''package android.content;public interface SharedPreferences {String getString(String k,String d);long getLong(String k,long d);}''',
'android/content/res/AssetManager.java':'''package android.content.res;import java.io.*;public class AssetManager {final File root;public AssetManager(File f){root=f;}public InputStream open(String p)throws IOException{return new FileInputStream(new File(root,p));}}''',
'android/os/Environment.java':'''package android.os;import java.io.*;public class Environment {public static File root;public static File getExternalStorageDirectory(){return root;}}''',
'com/sync/cinderbox/cloud/CloudRuntime.java':'''package com.sync.cinderbox.cloud;class CloudRuntime {static boolean safe(String v){throw new AssertionError("must not import saves");}}'''}
HARNESS=r'''package com.sync.cinderbox.cloud;
import java.nio.file.*;import java.nio.file.attribute.FileTime;import java.nio.channels.*;import java.security.*;import java.util.*;import org.json.*;import android.content.*;import android.content.res.*;import android.os.Environment;
public class BridgeBrandingTest {
 static int checks,cases,symlinks,symlinkSkipped;static byte[] old,next;static Path work;
 static void check(boolean ok,String why){checks++;if(!ok)throw new AssertionError(why);}
 interface Action {void run()throws Exception;}
 static void rejected(Action a)throws Exception {boolean rejected=false;try{a.run();}catch(Exception expected){rejected=true;}check(rejected,"bad assets rejected");}
 static String digest(byte[] b)throws Exception {StringBuilder s=new StringBuilder();for(byte x:MessageDigest.getInstance("SHA-256").digest(b))s.append(String.format("%02x",x&255));return s.toString();}
 static class Fixture {
  final Path root,external,assets;final Context c=new Context();
  Fixture()throws Exception {root=Files.createTempDirectory(work,"case-");external=Files.createDirectory(root.resolve("external"));assets=Files.createDirectories(root.resolve("assets/cloud-bridge"));c.files=Files.createDirectory(root.resolve("private")).toFile();c.assets=new AssetManager(assets.getParent().toFile());Environment.root=external.toFile();asset(next);cases++;}
  void asset(byte[] data)throws Exception {Files.write(assets.resolve("manifest.json"),data);index("{\"schemaVersion\":1,\"files\":[{\"name\":\"manifest.json\",\"sha256\":\""+digest(data)+"\"}]}");}
  void index(String value)throws Exception {Files.write(assets.resolve("index.json"),value.getBytes("UTF-8"));}
  Path manifest(String platform,byte[] bytes)throws Exception {Path p=Files.createDirectories(external.resolve("StardewValley/"+platform+"/Mods/Cinderbox.CloudBridge")).resolve("manifest.json");Files.write(p,bytes);Files.write(p.resolveSibling("Cinderbox.CloudBridge.dll"),new byte[]{3,4,5});return p;}
  void run()throws Exception {CloudPaths.refreshBridgeBranding(c);check(!Files.exists(c.files.toPath().resolve("cloud-state/launch.ticket")),"no migration ticket");}
  void unchanged(Path p,byte[] bytes)throws Exception {check(Arrays.equals(bytes,Files.readAllBytes(p)),"existing manifest preserved");}
 }
 static Map<String,String> tree(Path root)throws Exception {Map<String,String> out=new TreeMap<>();try(java.util.stream.Stream<Path> files=Files.walk(root)){for(Path p:(Iterable<Path>)files::iterator){out.put(root.relativize(p).toString(),Files.isRegularFile(p,LinkOption.NOFOLLOW_LINKS)?digest(Files.readAllBytes(p)):"directory-or-link");}}return out;}
 static void sameExcept(Map<String,String> before,Map<String,String> after,String... exceptions){for(String key:exceptions){before.remove(key);after.remove(key);}check(before.equals(after),"only approved manifest changes; no DLL/save/directory changes");}
 public static void main(String[] args)throws Exception {
  work=Paths.get(args[0]);old=Files.readAllBytes(Paths.get(args[1]));next=Files.readAllBytes(Paths.get(args[2]));check(digest(old).equals("062b8ab3164520506b07b1e14a1caa1bf7c4a7065964989846e2b5d6384b42a1"),"exact cloud.8 fixture");
  Fixture f=new Fixture();Path desktop=f.manifest("desktop",old),mobile=f.manifest("mobile",old);Files.createDirectories(f.external.resolve("StardewValley/desktop/Saves/test"));Files.write(f.external.resolve("StardewValley/desktop/Saves/test/keep"),new byte[]{7});Map<String,String> before=tree(f.external);f.run();f.unchanged(desktop,next);f.unchanged(mobile,next);sameExcept(before,tree(f.external),f.external.relativize(desktop).toString(),f.external.relativize(mobile).toString());
  f=new Fixture();desktop=f.manifest("desktop",next);FileTime stamp=FileTime.fromMillis(1234567890000L);Files.setLastModifiedTime(desktop,stamp);f.run();f.unchanged(desktop,next);check(Files.getLastModifiedTime(desktop).equals(stamp),"new manifest not rewritten");
  f=new Fixture();desktop=f.manifest("desktop",(new String(old,"UTF-8")+" ").getBytes("UTF-8"));before=tree(f.external);f.run();sameExcept(before,tree(f.external));
  f=new Fixture();before=tree(f.external);f.run();sameExcept(before,tree(f.external));
  f=new Fixture();desktop=f.manifest("desktop",old);f.c.pkg="other.package";before=tree(f.external);f.run();sameExcept(before,tree(f.external));
  for(String lockName:new String[]{"launch.lock","game.lock"}){f=new Fixture();desktop=f.manifest("desktop",old);before=tree(f.external);Path state=Files.createDirectories(f.c.files.toPath().resolve("cloud-state"));try(FileChannel channel=FileChannel.open(state.resolve(lockName),StandardOpenOption.CREATE,StandardOpenOption.WRITE);FileLock lock=channel.lock()){f.run();sameExcept(before,tree(f.external));}f.run();f.unchanged(desktop,next);}
  for(String invalid:new String[]{"{}","{\"schemaVersion\":2,\"files\":[]}","{\"schemaVersion\":1,\"files\":[]}","{\"schemaVersion\":1,\"files\":[{\"name\":\"manifest.json\",\"sha256\":\"no\"}]}","{\"schemaVersion\":1,\"files\":[{\"name\":\"manifest.json\",\"sha256\":\""+digest(next)+"\"},{\"name\":\"manifest.json\",\"sha256\":\""+digest(next)+"\"}]}"," ".repeat(16385)}){f=new Fixture();desktop=f.manifest("desktop",old);f.index(invalid);final Fixture bad=f;rejected(()->bad.run());f.unchanged(desktop,old);}
  f=new Fixture();desktop=f.manifest("desktop",old);Files.write(f.assets.resolve("manifest.json"),new byte[]{9});final Fixture tampered=f;rejected(()->tampered.run());f.unchanged(desktop,old);
  for(String key:new String[]{"UniqueID","Version","EntryDll","MinimumApiVersion","UpdateKeys","Extra"}){f=new Fixture();desktop=f.manifest("desktop",old);JSONObject changed=new JSONObject(new String(next,"UTF-8"));changed.put(key,"unexpected");f.asset(changed.toString().getBytes("UTF-8"));final Fixture bad=f;rejected(()->bad.run());f.unchanged(desktop,old);}
  for(boolean parent:new boolean[]{false,true}){f=new Fixture();desktop=f.manifest("desktop",old);Path target=f.root.resolve("original"),link=parent?desktop.getParent():desktop;Files.move(link,target);try{Files.createSymbolicLink(link,target);}catch(UnsupportedOperationException|FileSystemException noPrivilege){Files.move(target,link);symlinkSkipped++;continue;}before=tree(f.external);f.run();sameExcept(before,tree(f.external));check(Arrays.equals(old,Files.readAllBytes(parent?target.resolve("manifest.json"):target)),"symlink target untouched");symlinks++;}
  f=new Fixture();desktop=f.manifest("desktop",old);Files.delete(desktop);Files.createDirectory(desktop);before=tree(f.external);f.run();sameExcept(before,tree(f.external));
  System.out.println("PASS bridge branding: "+cases+" cases, "+checks+" assertions; symlink cases executed="+symlinks+", unsupported="+symlinkSkipped);
 }
}'''

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def run_jvm():
 BUILD.mkdir(parents=True,exist_ok=True);jar=BUILD/'json-20240303.jar'
 if not jar.exists():
  with urllib.request.urlopen('https://repo.maven.apache.org/maven2/org/json/json/20240303/json-20240303.jar',timeout=60) as r:data=r.read(1000000)
  assert hashlib.sha256(data).hexdigest()==JSON_SHA,'Pinned JSON test dependency mismatch'
  jar.write_bytes(data)
 assert sha(jar)==JSON_SHA
 assert hashlib.sha256(OLD).hexdigest()=='062b8ab3164520506b07b1e14a1caa1bf7c4a7065964989846e2b5d6384b42a1'
 src,classes=BUILD/'src',BUILD/'classes'
 for name,code in {**STUBS,'com/sync/cinderbox/cloud/BridgeBrandingTest.java':HARNESS}.items():
  p=src/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(code,encoding='utf8')
 classes.mkdir(parents=True,exist_ok=True);old=BUILD/'shipped-cloud8-manifest.json';old.write_bytes(OLD)
 subprocess.run([str(JAVA/'javac.exe'),'--release','11','-encoding','UTF-8','-cp',str(jar),'-d',str(classes),str(SOURCE/'CloudPaths.java'),*map(str,sorted(src.rglob('*.java')))],check=True,cwd=ROOT)
 result=subprocess.run([str(JAVA/'java.exe'),'-Dfile.encoding=UTF-8','-cp',os.pathsep.join(map(str,[classes,jar])),'com.sync.cinderbox.cloud.BridgeBrandingTest',str(BUILD),str(old),str(ROOT/'bridge/manifest.json')],cwd=ROOT,capture_output=True,text=True,encoding='utf8',errors='replace')
 (BUILD/'run.txt').write_text(result.stdout+result.stderr,encoding='utf8');assert result.returncode==0,result.stdout+result.stderr
 m=re.search(r'(\d+) cases, (\d+) assertions; symlink cases executed=(\d+), unsupported=(\d+)',result.stdout);assert m,result.stdout
 report={'passed':True,'scope':'Complete production CloudPaths; fake Android, pinned real JSON, temporary files only.','cases':int(m[1]),'assertions':int(m[2]),'symlink_cases_executed':int(m[3]),'symlink_cases_unsupported':int(m[4]),'json_dependency_sha256':JSON_SHA,'source_sha256':{p.relative_to(ROOT).as_posix():sha(p) for p in [SOURCE/'CloudPaths.java',SOURCE/'CloudHooks.java',Path(__file__)]},'output':result.stdout.strip(),'device_or_account_used':False}
 (BUILD/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(result.stdout.strip());return report

class BridgeBrandingTests(unittest.TestCase):
 def test_complete_production_migration(self):self.assertTrue(run_jvm()['passed'])
 def test_launcher_background_and_atomic_scope(self):
  hooks=(SOURCE/'CloudHooks.java').read_text('utf8');self.assertIn('final Context app=a.getApplicationContext();',hooks);self.assertIn('new Thread(()->{try{CloudPaths.refreshBridgeBranding(app);}',hooks)
  text=(SOURCE/'CloudPaths.java').read_text('utf8');migration=text[text.index('static void refreshBridgeBranding('):text.index('static void installBridge(')]
  for forbidden in ('beginLaunch(', 'preflight(', 'installBridge(', 'saves(', 'importOriginal(', 'createDirectories('):self.assertNotIn(forbidden,migration)
  self.assertIn('StandardCopyOption.ATOMIC_MOVE,StandardCopyOption.REPLACE_EXISTING',migration);self.assertIn('LinkOption.NOFOLLOW_LINKS',migration)
if __name__=='__main__':unittest.main()
