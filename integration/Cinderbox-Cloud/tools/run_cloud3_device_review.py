"""Repeatable cloud.3 UI review. Only an empty, uniquely named test folder is created.
Never confirms import/bind/claim/adopt/sync/restore or completes Steam login.
Theme/orientation observations are added separately after visual review.
"""
import json,time,uuid,re
import device_cloud_smoke as d

def check(value,message):
 if not value:raise AssertionError(message)
def capture(name):time.sleep(.6);return d.ui(name)
def back():d.adb('shell','input','keyevent','4');time.sleep(.4)
def click(r,**kw):d.tap(r,**kw);time.sleep(.6)
def farm(r,name):
 found=[n for n in r.iter('node') if n.get('content-desc','').startswith(name+'，')]
 check(len(found)==1,'Fixture row is absent');click(r,desc=found[0].get('content-desc'))
def main():
 name='CloudUiPreview_'+str(uuid.uuid4().int)[:15];remote='/sdcard/StardewValley/desktop/SavesCloud/'+name
 d.OUT.mkdir(parents=True,exist_ok=True)
 check(d.adb('shell','test','-e',remote,required=False)=='' ,'Unexpected fixture output')
 probe=d.adb('shell','sh','-c','"if [ -e '+remote+' ]; then echo EXISTS; fi"',required=False)
 check('EXISTS' not in probe,'Fixture already exists')
 d.adb('shell','mkdir',remote)
 report={}
 try:
  d.basic(True);report=json.loads((d.OUT/'basic-result.json').read_text(encoding='utf8'));report['main_pid']=int(report['main_pid']);report['fixture_name']=name;report['fixture_was_empty_directory']=True
  r=capture('list-fixture');initial_auth=any(t.startswith('Steam 已登录') for t in d.texts(r));report['authenticated_session_observed']=initial_auth;farm(r,'CloudUiPreview');r=capture('farm-detail');check('农场详情' in d.texts(r),'Detail did not open');check(len(d.nav(r))==4,'Bottom bar absent on detail');report['farm_detail_visible']=True
  click(r,text='返回存档');r=capture('toolbar-back-list');report['toolbar_back']='我的存档' in d.texts(r)
  farm(r,'CloudUiPreview');back();r=capture('system-back-list');report['system_back']='我的存档' in d.texts(r)
  farm(r,'CloudUiPreview');r=capture('detail-before-tabs');click(r,suffix=':id/nav_mods');r=capture('original-mods');mods=bool(d.nodes(r,suffix=':id/mods_title_label')) or '模组' in d.texts(r);check('农场详情' not in d.texts(r),'Cloud detail remained over Mods')
  click(r,desc='存档');r=capture('detail-after-tab-return');report['cloud_tab_state_restored']='农场详情' in d.texts(r)
  click(r,suffix=':id/nav_updates');r=capture('original-updates');updates=bool(d.nodes(r,suffix=':id/updates_title_label'));click(r,suffix=':id/nav_home');r=capture('original-home');home=bool(d.nodes(r,suffix=':id/play_button'));report['switch_original_tabs']=mods and updates and home
  click(r,desc='存档');r=capture('detail-from-home');click(r,suffix=':id/nav_home');r=capture('same-original-tab');report['reselect_previous_tab']=bool(d.nodes(r,suffix=':id/play_button')) and '农场详情' not in d.texts(r)
  click(r,desc='存档');r=capture('before-process-recreate');old=d.adb('shell','pidof',d.PACKAGE).strip();d.adb('shell','input','keyevent','3');time.sleep(1);d.adb('shell','am','kill',d.PACKAGE);time.sleep(2);dead=not d.adb('shell','pidof',d.PACKAGE,required=False).strip();d.adb('shell','am','start','-W','-n',d.ACTIVITY);time.sleep(3);r=capture('after-process-recreate');new=d.adb('shell','pidof',d.PACKAGE).strip();report['process_recreated']=dead and new!=old;report['activity_recreation_restored']=report['process_recreated'] and '农场详情' in d.texts(r) and len(d.nav(r))==4
  check(report['activity_recreation_restored'],'Selected cloud detail not restored after process death')
  back();r=capture('restored-list');click(r,text='更多');r=d.find_visible('more-scheduler','重试后台调度');click(r,text='重试后台调度');report['scheduler_retry_clicked']=True
  r=d.find_visible('more-diagnostics','诊断信息');click(r,text='诊断信息');r=capture('diagnostics');report['diagnostics_visible']='诊断信息' in d.texts(r) and '待同步任务' in d.texts(r)
  r=d.find_visible('diagnostics-scheduler','刷新诊断');report['scheduler_status_visible']=any('上次请求已获系统接受' in t and '不代表已执行' in t for t in d.texts(r))
  state=d.adb('shell','cmd','jobscheduler','get-job-state',d.PACKAGE,'47011',required=False).strip();report['periodic_job_system_state']=state;report['periodic_job_registered']=bool(state) and not any(x in state.lower() for x in ('unknown','not found','error','no job'))
  back();r=capture('list-after-diagnostics');click(r,text='更多');r=d.find_visible('more-import','导入本平台原存档',down=False);click(r,text='导入本平台原存档');r=capture('import-scope-confirmation');report['import_scope_explicit']=any('全部' in t and 'SavesCloud' in t and '不修改' in t for t in d.texts(r));click(r,text='取消');back();r=capture('list-before-login')
  now_auth=any(t.startswith('Steam 已登录') for t in d.texts(r));report['authenticated_session_preserved']=initial_auth and now_auth
  report['qr_received']=False;report['qr_fully_visible']=False
  if initial_auth:
   check(now_auth,'Existing authenticated session was lost during review')
   report['qr_not_retested_reason']='existing user-authenticated session retained'
  else:
   check(not now_auth and any(t.startswith('Steam 未登录') for t in d.texts(r)),'Account changed during review; stop before authentication actions')
   click(r,text='登录 Steam');qr=False
   for i in range(8):
    time.sleep(3);r=capture('login-qr-'+str(i));images=d.nodes(r,desc='Steam 登录二维码，仅在本页显示')
    if images:qr=True;break
   report['qr_received']=qr
   if qr:
    for i in range(6):
     image=d.nodes(r,desc='Steam 登录二维码，仅在本页显示')[0];b=d.bounds(image)
     if b[2]-b[0]==b[3]-b[1] and b[2]>b[0]:break
     w,h=d.bounds(list(r)[0])[2:4];d.adb('shell','input','swipe',w//2,int(h*.68),w//2,int(h*.28),350);r=capture('qr-scroll-'+str(i))
    r=capture('qr-full');b=d.bounds(d.nodes(r,desc='Steam 登录二维码，仅在本页显示')[0]);report['qr_bounds']=b;report['qr_fully_visible']=b[2]-b[0]==b[3]-b[1] and b[2]>b[0]
  report['cloud_pid_after_qr']=int(d.adb('shell','pidof',d.PACKAGE+':cloud').strip());report['main_pid']=int(d.adb('shell','pidof',d.PACKAGE).strip())
  log=d.adb('logcat','-d','-t','800','--pid='+str(report['cloud_pid_after_qr']),required=False);log=re.sub(r'https?://\S+','<url-redacted>',log);(d.OUT/'cloud-logcat.txt').write_text(log,encoding='utf8');report['cloud_fatal']=any(s in log for s in ('FATAL EXCEPTION','NoClassDefFoundError','ClassNotFoundException','ExceptionInInitializerError'))
  if not initial_auth:back();r=capture('list-after-qr')
  back();r=capture('home-after-cloud-back');report['cloud_back_returns_home']=bool(d.nodes(r,suffix=':id/play_button'))
  qr_ok=report['authenticated_session_preserved'] if initial_auth else report['qr_received'] and report['qr_fully_visible']
  report['ok']=all(report.get(k) for k in ('bottom_navigation_four_items','cloud_fragment_opened','toolbar_back','system_back','switch_original_tabs','reselect_previous_tab','cloud_tab_state_restored','activity_recreation_restored','diagnostics_visible','scheduler_retry_clicked','periodic_job_registered','scheduler_status_visible')) and qr_ok and not report['cloud_fatal']
 finally:
  # rmdir only succeeds for the empty folder this review created; never recursive.
  cleanup=d.adb('shell','rmdir',remote,required=False);report['fixture_cleanup_output']=cleanup;report['fixture_removed']=not d.adb('shell','ls','-d',remote,required=False).strip();(d.OUT/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps(report,ensure_ascii=False,indent=2))
 check(report.get('ok'),'Cloud UI review failed')
if __name__=='__main__':main()
