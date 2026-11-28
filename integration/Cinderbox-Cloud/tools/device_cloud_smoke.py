"""Cloud.3 UI helpers; never authenticate, synchronize or enter the game."""
from __future__ import annotations
import argparse,hashlib,json,re,subprocess,time,xml.etree.ElementTree as ET
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ADB=ROOT.parent/'.tools/android-sdk/platform-tools/adb.exe'
SERIAL='127.0.0.1:16384';PACKAGE='com.sync.cinderbox'
ACTIVITY=PACKAGE+'/com.game.cinderbox.launcher.LauncherActivity'
OUT=ROOT/'evidence/cloud-ui-cloud.3-final'
def adb(*args,binary=False,required=True):
 r=subprocess.run([str(ADB),'-s',SERIAL,*map(str,args)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 if required and r.returncode:raise RuntimeError(r.stderr.decode('utf8','replace')+r.stdout.decode('utf8','replace'))
 return r.stdout if binary else r.stdout.decode('utf8','replace')
def ui(name):
 OUT.mkdir(parents=True,exist_ok=True);remote='/sdcard/cinderbox-cloud3-ui.xml'
 for _ in range(3):
  adb('shell','rm','-f',remote);adb('shell','uiautomator','dump',remote,required=False)
  xml=adb('shell','cat',remote,required=False)
  try:r=ET.fromstring(xml);break
  except ET.ParseError:time.sleep(.5)
 else:raise RuntimeError('No UI dump')
 (OUT/(name+'.xml')).write_text(xml,encoding='utf8');(OUT/(name+'.png')).write_bytes(adb('exec-out','screencap','-p',binary=True));return r
def nodes(r,*,text=None,suffix=None,desc=None):
 return [n for n in r.iter('node') if (text is None or n.get('text')==text) and (suffix is None or n.get('resource-id','').endswith(suffix)) and (desc is None or n.get('content-desc','')==desc)]
def bounds(n):return list(map(int,re.findall(r'\d+',n.get('bounds',''))))
def tap(r,*,text=None,suffix=None,desc=None):
 found=nodes(r,text=text,suffix=suffix,desc=desc)
 if len(found)!=1:raise RuntimeError('Expected one target: '+str(text or suffix or desc)+'; found '+str(len(found)))
 b=bounds(found[0])
 if len(b)!=4 or b[0]>=b[2] or b[1]>=b[3]:raise RuntimeError('Invisible target')
 adb('shell','input','tap',(b[0]+b[2])//2,(b[1]+b[3])//2)
def texts(r):return [n.get('text') for n in r.iter('node') if n.get('text') and n.get('password')!='true']
def summary(r):return [{'text':n.get('text'),'description':n.get('content-desc'),'id':n.get('resource-id'),'bounds':n.get('bounds'),'selected':n.get('selected')} for n in r.iter('node') if (n.get('text') or n.get('clickable')=='true') and n.get('password')!='true']
def find_visible(name,text,attempts=8,down=True):
 r=ui(name)
 for i in range(attempts):
  if nodes(r,text=text):return r
  w,h=bounds(list(r)[0])[2:4];x=w//2
  adb('shell','input','swipe',x,int(h*(.72 if down else .24)),x,int(h*(.25 if down else .72)),300);time.sleep(.3);r=ui(name+'-scroll-'+str(i))
 raise RuntimeError('Text not visible: '+text)
def nav(r):
 found=nodes(r,suffix=':id/bottom_nav')
 return [n for n in list(found[0])[0] if n.get('class')=='android.widget.FrameLayout'] if len(found)==1 and list(found[0]) else []
def resumed():return [s.strip() for s in adb('shell','dumpsys','activity','activities').splitlines() if 'mResumedActivity' in s or 'topResumedActivity' in s]
def basic(install=False):
 apk=ROOT/'dist/Cinderbox-Cloud-0.8.1-cloud-test.apk';report={'serial':SERIAL,'apk_sha256':hashlib.sha256(apk.read_bytes()).hexdigest(),'real_steam_login':False,'real_cloud_writes':False,'game_entered':False}
 if install:report['install']=adb('install','-r',apk)
 adb('shell','am','force-stop',PACKAGE);report['launcher_start']=adb('shell','am','start','-W','-n',ACTIVITY);time.sleep(3);r=ui('launcher')
 report['main_pid']=adb('shell','pidof',PACKAGE).strip();report['original_installed']=bool(adb('shell','pm','path','com.game.cinderbox',required=False).strip());report['companion_installed']=bool(adb('shell','pm','path','com.sdvsync',required=False).strip())
 report['bottom_navigation_four_items']=len(nav(r))==4 and [n.get('content-desc','').split(',')[0] for n in nav(r)]==['首页','模组','更新','存档']
 tap(r,desc='存档');time.sleep(3);r=ui('cloud-list')
 report['cloud_fragment_opened']='我的存档' in texts(r);report['same_host_activity']=any('com.game.cinderbox.launcher.LauncherActivity' in s for s in resumed());report['farm_list_visible']='我的存档' in texts(r);report['cloud_status_visible']=any('Steam' in t for t in texts(r));report['cloud_pid_after_qr']=adb('shell','pidof',PACKAGE+':cloud',required=False).strip()
 (OUT/'basic-result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report,ensure_ascii=False,indent=2))
 if not all(report[k] for k in ('bottom_navigation_four_items','cloud_fragment_opened','same_host_activity','farm_list_visible','cloud_status_visible')):raise SystemExit(1)
def main():
 global OUT
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--install',action='store_true');p.add_argument('--capture');p.add_argument('--output',type=Path);a=p.parse_args()
 if a.output:OUT=a.output
 if a.capture:print(json.dumps(summary(ui(a.capture)),ensure_ascii=False,indent=2))
 else:basic(a.install)
if __name__=='__main__':main()
