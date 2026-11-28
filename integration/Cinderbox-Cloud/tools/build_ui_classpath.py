"""Fetch pinned compile-only AndroidX/Material APIs; never package these JARs."""
from pathlib import Path
import hashlib,json,urllib.request,zipfile
ROOT=Path(__file__).resolve().parents[1]
ARTIFACTS=[('com.google.android.material','material','1.11.0'),('androidx.fragment','fragment','1.8.3'),('androidx.activity','activity','1.9.2'),('androidx.core','core','1.13.1'),('androidx.appcompat','appcompat','1.7.0'),('androidx.lifecycle','lifecycle-viewmodel-android','2.8.5'),('androidx.lifecycle','lifecycle-runtime-android','2.8.5'),('androidx.lifecycle','lifecycle-livedata-core','2.8.5'),('androidx.savedstate','savedstate','1.2.1')]
def prepare():
 folder=ROOT.parent/'.tools/ui-compile-only';folder.mkdir(parents=True,exist_ok=True);jars=[];records=[]
 for group,name,version in ARTIFACTS:
  url='https://dl.google.com/dl/android/maven2/'+group.replace('.','/')+'/'+name+'/'+version+'/'+name+'-'+version+'.aar'
  aar=folder/(name+'-'+version+'.aar');jar=aar.with_suffix('.jar')
  if not aar.exists():
   with urllib.request.urlopen(url,timeout=90) as response: data=response.read()
   with zipfile.ZipFile(__import__('io').BytesIO(data)) as z:z.getinfo('classes.jar')
   aar.write_bytes(data)
  with zipfile.ZipFile(aar) as z:jar.write_bytes(z.read('classes.jar'))
  jars.append(jar);records.append({'coordinate':group+':'+name+':'+version,'url':url,'sha256':hashlib.sha256(aar.read_bytes()).hexdigest(),'compile_only':True})
 # Existing Kotlin/coroutine and annotation APIs are supplied by the network classpath.
 for group,name,version in [('androidx.lifecycle','lifecycle-common-jvm','2.8.5'),('androidx.annotation','annotation-jvm','1.8.2')]:
  jar=folder/(name+'-'+version+'.jar');url='https://dl.google.com/dl/android/maven2/'+group.replace('.','/')+'/'+name+'/'+version+'/'+jar.name
  if not jar.exists():
   with urllib.request.urlopen(url,timeout=90) as response:jar.write_bytes(response.read())
  jars.append(jar);records.append({'coordinate':group+':'+name+':'+version,'url':url,'sha256':hashlib.sha256(jar.read_bytes()).hexdigest(),'compile_only':True})
 (folder/'manifest.json').write_text(json.dumps(records,indent=2),encoding='utf-8');return jars
if __name__=='__main__':print('\n'.join(map(str,prepare())))
