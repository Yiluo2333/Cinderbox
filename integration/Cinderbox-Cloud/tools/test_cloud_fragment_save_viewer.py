"""Execute exact viewer/settings/confirmation bodies with JVM View/IPC fakes.

This checks production branches and their effects, not Android rendering or Steam.
"""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import unittest
import test_cloud_theme as theme_test

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "cloud-android/src/com/sync/cinderbox/cloud/CloudFragment.java"
BUILD = ROOT / "build/fragment-save-viewer-validation"
METHODS = ("validViewerTab", "viewerCategory", "viewerTabTitle", "openViewer",
           "requestSaveDetails", "selectViewerSource", "selectViewerTab",
           "acceptSaveDetails", "renderViewer", "revealViewerTab", "renderMore", "renderAdvanced",
           "renderFarm", "renderBackups", "subheading", "handleBack",
           "platformName", "platformLabel", "farmName", "presence", "queueLabel",
           "friendlyMessage", "confirmBind", "confirmClaim", "confirmImport",
           "confirmPreflight", "confirmAdopt", "confirmRetry", "confirmRestore",
           "confirmTransfer", "conflict", "requireAccount", "sameIdentity",
           "base", "send", "receive", "invalidate", "sync")


def extract_methods(source):
    output = []
    for name in METHODS:
        match = re.search(r"    (?:private|public) (?:static )?[\w<>]+ " + name + r"\(", source)
        if not match:
            raise AssertionError("Missing production method: " + name)
        opening = source.index("{", match.end())
        depth, end = 1, opening + 1
        while depth:
            depth += (source[end] == "{") - (source[end] == "}")
            end += 1
        output.append(source[match.start():end])
    return "\n".join(output)


HARNESS = r'''import java.util.*;import java.util.concurrent.atomic.AtomicLong;
public class CloudFragmentSaveViewerTest {
 static final String LIST="list",FARM="farm",LOGIN="login",MORE="more",ADVANCED="advanced",DIAGNOSTICS="diagnostics",BACKUPS="backups",VIEWER="viewer",LOGIN_CHOOSE="choose";
 static final AtomicLong IDS=new AtomicLong(100);static int checks;
 String screen=LIST,platform="desktop",selectedFarm="lala_123",loginMethod=LOGIN_CHOOSE,account="76561198000000001",steamId=account,boundAccount=account,accountName="synthetic-account";
 String viewerSource="local",viewerTab="farmer",viewerTitle="",viewerMessage="",note="ready",lastResult="",listMessage="",queue="";
 boolean viewerLoading,authenticated=true,busy,cloudKnown,listLoaded,listLoading,started=true,connected=true,qrWanted,localAccountDesktopConfirmed,localAccountMobileConfirmed;
 long lastListAt;int renders,saves,refreshes,statuses;String toast="",messageTitle="",messageText="";
 final ArrayList<Bundle> viewerSections=new ArrayList<>();final ArrayList<String> backups=new ArrayList<>();
 final LinkedHashMap<String,Farm> farms=new LinkedHashMap<>();final HashMap<Long,Pending> pending=new HashMap<>();final HashMap<String,Long> latest=new HashMap<>();
 Messenger service=new Messenger(),reply=new Messenger();LinearLayout page=new LinearLayout();TextView statusText,accountTitle,accountDetails;Confirm confirmation;AlertDialog dialog;
 static class View {int left,width;final List<OnLayoutChangeListener> layouts=new ArrayList<>();interface OnClickListener {void onClick(View v);}interface OnLayoutChangeListener {void onLayoutChange(View v,int l,int t,int r,int b,int ol,int ot,int or,int ob);}int getLeft(){return left;}int getWidth(){return width;}void addOnLayoutChangeListener(OnLayoutChangeListener l){layouts.add(l);}void removeOnLayoutChangeListener(OnLayoutChangeListener l){layouts.remove(l);}void dispatchLayoutChange(){for(OnLayoutChangeListener l:new ArrayList<>(layouts))l.onLayoutChange(this,left,0,left+width,48,0,0,0,0);}}
 static class TextView extends View {String text="";void setTextColor(int color){}}
 static class Button extends TextView {View.OnClickListener click;boolean protect;void performClick(){click.onClick(this);}}
 static class LinearLayout extends View {List<View> children=new ArrayList<>();LinearLayout(){}LinearLayout(Object c){}void setGravity(int g){}void addView(View v){children.add(v);}void addView(View v,LayoutParams p){children.add(v);}static class LayoutParams {LayoutParams(int w,int h){}LayoutParams(int w,int h,float weight){}}}
 static class HorizontalScrollView extends View {View child;int scrollX,scrollCalls;HorizontalScrollView(Object c){}void setHorizontalScrollBarEnabled(boolean v){}void addView(View v){child=v;}void scrollTo(int x,int y){scrollCalls++;scrollX=Math.max(0,Math.min(x,child.getWidth()-getWidth()));}void layoutTabs(int viewport){width=viewport;LinearLayout row=(LinearLayout)child;int x=0;for(View v:row.children){v.left=x;v.width=120;x+=v.width;}row.width=x;dispatchLayoutChange();}}
 static class Gravity {static final int CENTER_VERTICAL=1;}
 static class Bundle {Map<String,Object> values=new HashMap<>();Bundle(){}Bundle(Bundle b){values.putAll(b.values);}void putString(String k,String v){values.put(k,v);}void putLong(String k,long v){values.put(k,v);}void putBoolean(String k,boolean v){values.put(k,v);}void putParcelableArrayList(String k,ArrayList<Bundle> v){values.put(k,v);}String getString(String k,String d){Object v=values.get(k);return v instanceof String?(String)v:d;}long getLong(String k,long d){Object v=values.get(k);return v instanceof Long?(Long)v:d;}boolean getBoolean(String k){return getBoolean(k,false);}boolean getBoolean(String k,boolean d){Object v=values.get(k);return v instanceof Boolean?(Boolean)v:d;}boolean containsKey(String k){return values.containsKey(k);}@SuppressWarnings("unchecked") ArrayList<Bundle> getParcelableArrayList(String k){return (ArrayList<Bundle>)values.get(k);}@SuppressWarnings("unchecked") ArrayList<String> getStringArrayList(String k){return (ArrayList<String>)values.get(k);}}
 static class Request {final String op;final Bundle data;Request(String o,Bundle b){op=o;data=new Bundle(b);}}
 static class RemoteException extends Exception {}
 static class Messenger {final List<Request> requests=new ArrayList<>();boolean fail;void send(Request r)throws RemoteException {if(fail)throw new RemoteException();requests.add(r);}}
 static class CloudIpc {static Request request(String op,Bundle b,Messenger reply){return new Request(op,b);}}
 static class Pending {final String op,platform,farm,account,source;Pending(String o,String p,String f,String a,String s){op=o;platform=p;farm=f;account=a;source=s;}}
 static class Farm {final String name,queue;final boolean local,known,cloud;Farm(String n,boolean l,boolean k,boolean c,String q){name=n;local=l;known=k;cloud=c;queue=q;}}
 static class Confirm {String title,message;boolean destructive;Runnable action;Confirm(String t,String m,boolean d,Runnable r){title=t;message=m;destructive=d;action=r;}void accept(){action.run();}}
 interface DialogClick {void onClick(Object d,int n);}
 static class AlertDialog {String title,message;DialogClick neutral,positive;static class Builder {AlertDialog d=new AlertDialog();Builder(Object c){}Builder setTitle(String s){d.title=s;return this;}Builder setMessage(String s){d.message=s;return this;}Builder setNegativeButton(String s,DialogClick l){return this;}Builder setNeutralButton(String s,DialogClick l){d.neutral=l;return this;}Builder setPositiveButton(String s,DialogClick l){d.positive=l;return this;}AlertDialog create(){return d;}}}
 Object requireContext(){return this;}int uiColor(String role){return 0;}
 TextView text(LinearLayout p,String s,int n,String role){return text(p,s,n,role,false);}TextView text(LinearLayout p,String s,int n,String role,boolean bold){TextView t=new TextView();t.text=s;p.addView(t);return t;}
 LinearLayout card(LinearLayout p){LinearLayout c=new LinearLayout();p.addView(c);return c;}
 Button button(String s,View.OnClickListener l,boolean protect){Button b=new Button();b.text=s;b.click=l;b.protect=protect;return b;}Button textButton(String s,View.OnClickListener l){return button(s,l,false);}Button cardTextButton(String s,View.OnClickListener l){return button(s,l,false);}
 void toast(String s){toast=s;}void saveScroll(){saves++;}void clearSensitive(){}void dismissDialogs(){}void updateStatus(){}void showQr(String s){}void renderRows(){}void renderLoginNotifications(LinearLayout p){}
 void refreshList(){refreshes++;}void receiveStatus(Bundle b){statuses++;}void openLogin(){screen=LOGIN;}void selectLoginMethod(String s){loginMethod=s;}
 void showMessage(String title,String message){messageTitle=title;messageText=message;}void showDialog(AlertDialog d,boolean destructive){dialog=d;}
 void confirm(String title,String message,boolean destructive,Runnable action){confirmation=new Confirm(title,message,destructive,action);}
 void navigate(String s){screen=s;render();}void render(){renders++;page=new LinearLayout();statusText=null;accountTitle=null;accountDetails=null;if(VIEWER.equals(screen))renderViewer();else if(MORE.equals(screen))renderMore();else if(ADVANCED.equals(screen))renderAdvanced();else if(FARM.equals(screen))renderFarm();else if(BACKUPS.equals(screen))renderBackups();}
__METHODS__
 static void check(boolean v,String why){checks++;if(!v)throw new AssertionError(why);}
 static void collect(View v,List<TextView> all){if(v instanceof TextView)all.add((TextView)v);if(v instanceof LinearLayout)for(View c:((LinearLayout)v).children)collect(c,all);if(v instanceof HorizontalScrollView&&((HorizontalScrollView)v).child!=null)collect(((HorizontalScrollView)v).child,all);}
 List<TextView> texts(){List<TextView> all=new ArrayList<>();collect(page,all);return all;}boolean has(String s){return texts().stream().anyMatch(t->t.text.equals(s));}boolean contains(String s){return texts().stream().anyMatch(t->t.text.contains(s));}
 Button find(String s){return (Button)texts().stream().filter(t->t instanceof Button&&t.text.equals(s)).findFirst().orElseThrow(()->new AssertionError("Missing button "+s));}
 HorizontalScrollView tabs(){return (HorizontalScrollView)page.children.stream().filter(v->v instanceof HorizontalScrollView).findFirst().orElseThrow(()->new AssertionError("Missing viewer tab strip"));}
 Request last(){return service.requests.get(service.requests.size()-1);}int requests(){return service.requests.size();}
 static Bundle row(String label,String value){Bundle b=new Bundle();b.putString("label",label);b.putString("value",value);return b;}
 static Bundle section(String key,String title,boolean truncated,Bundle... rows){Bundle b=new Bundle();b.putString("key",key);b.putString("title",title);b.putBoolean("truncated",truncated);b.putParcelableArrayList("rows",new ArrayList<>(Arrays.asList(rows)));return b;}
 static Bundle success(){Bundle b=new Bundle();b.putString("status","OK");b.putString("detailsTitle","lala 农场");b.putParcelableArrayList("sections",new ArrayList<>(Arrays.asList(section("farmer","农场主",false,row("姓名","lala")),section("skills","技能",false,row("耕种","10")),section("relationships","人际关系",false,row("Robin","8 心")),section("animals","动物",false,row("小鸡","1 只")),section("bundles","社区中心",true,row("春季采集","完成")),section("museum","博物馆",false,row("捐赠","60")),section("crafting","制作",false,row("已制作","12")),section("cooking","烹饪",false,row("已烹饪","5")))));return b;}
 Bundle response(Request r){Bundle b=success();b.putString("op",r.op);b.putString("account",account);b.putString("platform",r.data.getString("platform",""));b.putString("farm",r.data.getString("farm",""));b.putString("detailsSource",r.data.getString("source",""));b.putLong("requestId",r.data.getLong("requestId",-1));return b;}
 public static void main(String[] args){
  check(validViewerTab("farmer")&&validViewerTab("crafting")&&!validViewerTab("inventory"),"only Companion categories are valid, without an invented inventory");
  check(viewerCategory("skills").equals("farmer")&&viewerCategory("cooking").equals("crafting"),"eight sections map into six Companion tabs");
  CloudFragmentSaveViewerTest f=new CloudFragmentSaveViewerTest();f.farms.put(f.selectedFarm,new Farm(f.selectedFarm,true,true,true,""));f.screen=FARM;f.render();
  check(f.has("查看存档内容")&&f.has("从 Steam 下载到本机")&&f.has("上传本机存档到 Steam")&&f.has("查看备份"),"farm page exposes the four everyday actions");
  f.find("查看存档内容").performClick();check(f.screen.equals(VIEWER)&&f.viewerSource.equals("local")&&f.viewerTab.equals("farmer"),"farm viewer defaults to an available local save");
  check(f.requests()==1&&f.last().op.equals("saveDetails")&&f.last().data.getString("farm","").equals("lala_123")&&f.last().data.getString("source","").equals("local"),"opening viewer emits only a scoped readonly details request");
  check(f.viewerLoading&&f.contains("正在读取存档内容")&&f.contains("只读查看"),"loading state communicates readonly viewing");
  Request initial=f.last();f.receive(f.response(initial),false);check(!f.viewerLoading&&f.viewerSections.size()==8&&f.viewerTitle.equals("lala 农场"),"matching IPC result populates all eight sections");
  check(f.has("农场主")&&f.has("人际关系")&&f.has("动物")&&f.has("社区中心")&&f.has("博物馆")&&f.has("制作"),"all six Companion tabs render");
  HorizontalScrollView initialTabs=f.tabs();check(((LinearLayout)initialTabs.child).children.size()==6&&initialTabs.scrollCalls==0&&initialTabs.layouts.size()==1,"six real tabs wait for measured layout before scrolling");initialTabs.layoutTabs(320);check(initialTabs.scrollX==0&&initialTabs.layouts.isEmpty(),"initial farmer tab remains visible at the start and removes the one-shot listener");
  check(f.has("姓名：lala")&&f.has("耕种：10")&&!f.has("Robin：8 心"),"farmer tab joins farmer and skill label/value rows");
  int count=f.requests();for(String tab:new String[]{"relationships","animals","bundles","museum","crafting"})f.selectViewerTab(tab);
  check(f.requests()==count&&f.viewerTab.equals("crafting")&&f.has("已制作：12")&&f.has("已烹饪：5"),"tab navigation joins crafting/cooking without IPC or synchronization");
  HorizontalScrollView craftingTabs=f.tabs();check(craftingTabs!=initialTabs&&craftingTabs.scrollCalls==0,"rebuilding for crafting defers selection reveal until the new tab strip has a width");craftingTabs.layoutTabs(320);Button crafting=f.find("制作");check(craftingTabs.scrollX>0&&crafting.getLeft()>=craftingTabs.scrollX&&crafting.getLeft()+crafting.getWidth()<=craftingTabs.scrollX+craftingTabs.getWidth(),"after layout the selected crafting button is fully visible in the viewport");check(((LinearLayout)craftingTabs.child).children.size()==6&&craftingTabs.layouts.isEmpty(),"revealing crafting preserves all six buttons and is one-shot");int scrolled=craftingTabs.scrollCalls;craftingTabs.dispatchLayoutChange();check(craftingTabs.scrollCalls==scrolled,"later layout notifications do not force the user's strip position back");
  f.selectViewerTab("animals");HorizontalScrollView middleTabs=f.tabs();middleTabs.layoutTabs(320);Button animals=f.find("动物");check(middleTabs.scrollX==animals.getLeft()-(middleTabs.getWidth()-animals.getWidth())/2,"middle selections are centered when space permits");
  f.selectViewerTab("farmer");HorizontalScrollView returnedTabs=f.tabs();returnedTabs.layoutTabs(320);check(returnedTabs.scrollX==0,"returning to farmer brings the first tab back without a stale crafting offset");
  f.selectViewerTab("bundles");check(f.has("内容较多，仅显示前一部分。"),"truncated data is explicitly marked");f.selectViewerTab("inventory");check(f.viewerTab.equals("bundles"),"invalid tabs cannot enter viewer state");
  f.selectViewerSource("cloud");check(f.requests()==count+1&&f.last().op.equals("saveDetails")&&f.last().data.getString("source","").equals("cloud")&&f.viewerSections.isEmpty(),"source switching clears old contents and requests only cloud details");
  Request cloud=f.last();int before=f.renders;f.receive(f.response(initial),false);check(f.renders==before&&f.viewerLoading&&f.viewerSections.isEmpty(),"late local response cannot replace cloud loading");
  Bundle wrongSource=f.response(cloud);wrongSource.putString("detailsSource","local");f.receive(wrongSource,false);check(f.viewerSections.isEmpty()&&f.viewerLoading,"mismatched response source is discarded");
  f.requestSaveDetails();Request latest=f.last();f.receive(f.response(cloud),false);check(f.viewerSections.isEmpty(),"older same-source response cannot replace latest request");f.receive(f.response(latest),false);
  check(!f.viewerLoading&&f.viewerSections.size()==8&&f.contains("Steam 云端版本"),"latest matching cloud result renders readonly");
  count=f.requests();f.selectViewerSource("cloud");f.selectViewerSource("invalid");check(f.requests()==count,"same or invalid source never refetches or syncs");
  f.requestSaveDetails();Request wrongFarm=f.last();Bundle farmResult=f.response(wrongFarm);farmResult.putString("farm","other_999");f.receive(farmResult,false);check(f.viewerLoading,"foreign farm response cannot populate viewer");
  f.requestSaveDetails();Bundle accountResult=f.response(f.last());accountResult.putString("account","76561198000000002");count=f.requests();f.receive(accountResult,false);check(f.viewerLoading&&f.requests()==count+1&&f.last().op.equals("subscribe"),"foreign account result refreshes status without accepting details");
  f.requestSaveDetails();Request leaving=f.last();f.handleBack();before=f.renders;f.receive(f.response(leaving),false);check(f.screen.equals(FARM)&&f.renders==before,"late response after Back cannot reopen viewer");
  f.openViewer("local");Bundle error=f.response(f.last());error.putString("status","ERROR");error.putString("message","PARSE_ERROR: 存档文件损坏");error.values.remove("detailsSource");f.receive(error,false);
  check(!f.viewerLoading&&f.viewerSections.isEmpty()&&f.has("存档文件损坏")&&f.has("重新读取"),"errors without detailsSource appear inline with retry");
  check(f.messageTitle.isEmpty()&&f.refreshes==0,"readonly response path triggers no modal or list/sync refresh");
  f.acceptSaveDetails(new Bundle());check(f.has("暂时没有可显示的内容"),"empty results have readable feedback");
  Bundle empty=success();empty.putParcelableArrayList("sections",new ArrayList<>(Arrays.asList(section("farmer","农场主",false))));f.viewerTab="farmer";f.acceptSaveDetails(empty);check(f.has("存档中没有记录"),"empty rows have explicit feedback");
  f.viewerTab="animals";f.render();check(f.has("存档中没有这类记录"),"absent category has explicit feedback");
  f.connected=false;count=f.requests();f.requestSaveDetails();check(!f.viewerLoading&&f.contains("暂时无法读取")&&f.requests()==count,"disconnected request exits loading with no IPC");f.connected=true;
  f.screen=LIST;count=f.requests();f.requestSaveDetails();check(f.requests()==count,"viewer request cannot run on another screen");f.selectedFarm="";f.screen=VIEWER;f.requestSaveDetails();check(f.requests()==count,"viewer request needs a farm");f.selectedFarm="lala_123";
  f.screen=MORE;f.render();check(f.has("首次使用：确认同步账号")&&f.has("用此账号同步本地存档"),"necessary first local-account confirmation is setup");
  check(f.has("高级操作 · 日常无需使用")&&!f.has("同步本平台全部农场")&&!f.has("将未分配的离线记录交给此账号"),"ordinary settings separate clearly marked advanced actions");
  check(f.contains("此步骤不会上传存档")&&!f.contains("可忽略"),"required setup is not described as ignorable");check(f.contains("仅首次从原版带入时使用，平时无需操作"),"original-copy helper identifies its one-time use");
  f.localAccountDesktopConfirmed=true;f.render();check(!f.has("用此账号同步本地存档")&&f.has("2. 电脑版本机存档账号已确认。"),"completed platform setup hides redundant claim");
  f.boundAccount="76561198000000002";f.render();check(f.has("使用此 Steam 账号")&&!f.has("用此账号同步本地存档")&&!f.has("2. 电脑版本机存档账号已确认。")&&f.contains("完成第1步后"),"old bound-account confirmation cannot bypass either setup step after switching Steam login");f.boundAccount=f.steamId;
  f.platform="mobile";f.render();check(f.has("用此账号同步本地存档"),"setup completion is platform isolated");f.platform="desktop";
  f.find("高级操作 · 日常无需使用").performClick();check(f.screen.equals(ADVANCED)&&f.contains("日常无需使用")&&f.contains("需要一次比较并同步")&&f.contains("网络恢复后仍未继续"),"advanced page explains when actions are needed");
  f.handleBack();check(f.screen.equals(MORE),"advanced Back returns to settings");
  count=f.requests();f.confirmClaim();check(f.requests()==count&&f.confirmation.message.contains("全部农场")&&f.confirmation.message.contains("另一个平台不受影响")&&f.confirmation.message.contains("不会上传"),"claim confirmation discloses whole-platform account-only scope");f.confirmation.accept();check(f.last().op.equals("claim")&&f.last().data.getString("steamId","").equals(f.steamId),"only confirmed claim sends account registration");
  f.confirmClaim();count=f.requests();f.platform="mobile";f.confirmation.accept();check(f.requests()==count,"claim rejects platform change");f.platform="desktop";
  f.confirmImport();count=f.requests();check(f.confirmation.message.contains("全部普通农场")&&f.confirmation.message.contains("快速存档不复制")&&f.confirmation.message.contains("不会上传"),"import discloses copies and exclusions");f.confirmation.accept();check(f.requests()==count+1&&f.last().op.equals("import"),"import runs only after confirmation");
  f.confirmPreflight();check(f.confirmation.message.contains("全部本机和云端农场")&&f.confirmation.message.contains("上传或下载")&&f.confirmation.message.contains("要求选择"),"batch sync discloses broad transfer and conflict effects");f.confirmation.accept();check(f.last().op.equals("preflight"),"batch sync uses explicit operation");
  f.confirmAdopt();check(f.confirmation.message.contains("电脑版与手机版")&&f.confirmation.message.contains("全部农场")&&f.confirmation.message.contains("未分配")&&f.confirmation.message.contains("混有其他账号内容请取消"),"adopt discloses both-platform offline ownership scope");count=f.requests();String originalId=f.steamId;f.steamId="76561198000000002";f.confirmation.accept();check(f.requests()==count,"adopt rejects account change");f.steamId=originalId;
  f.confirmRetry();check(f.confirmation.message.contains("电脑版与手机版")&&f.confirmation.message.contains("全部农场"),"retry discloses complete account scope");
  f.screen=BACKUPS;f.render();check(f.contains("仅在需要找回旧版本时使用，平时无需恢复"),"backup page identifies when recovery is needed");
  f.confirmRestore("snapshot-1");check(f.confirmation.destructive&&f.confirmation.message.contains("其他农场不会改变")&&f.confirmation.message.contains("不会立即上传")&&!f.confirmation.message.contains("SavesCloud"),"restore gives scoped overwrite confirmation");count=f.requests();f.account="changed";f.confirmation.accept();check(f.requests()==count,"restore rejects account change");f.account=originalId;
  for(boolean upload:new boolean[]{true,false}){f.confirmTransfer(upload);check(f.confirmation.destructive&&f.confirmation.message.contains("替换前会备份")&&f.confirmation.message.contains("其他农场不会改变"),"manual transfer requires scoped overwrite consent");f.confirmation.accept();check(f.last().op.equals("sync")&&f.last().data.getString("policy","").equals(upload?"LOCAL_WINS":"REMOTE_WINS"),"manual transfer selects explicit direction");}
  f.conflict();check(f.dialog.message.contains("游戏天数相同也可能是不同版本"),"conflicts never select automatically by game day");f.dialog.neutral.onClick(null,0);count=f.requests();f.steamId="changed";f.confirmation.accept();check(f.requests()==count,"conflict overwrite rejects account change");f.steamId=originalId;
  f.authenticated=false;count=f.requests();f.confirmClaim();f.confirmAdopt();f.confirmTransfer(true);f.conflict();check(f.requests()==count&&f.toast.contains("先登录"),"account-required actions reject signed-out operations");
  f.authenticated=true;f.viewerSections.add(section("farmer","old account",false));f.viewerLoading=true;f.invalidate();check(f.viewerSections.isEmpty()&&!f.viewerLoading&&f.viewerTitle.isEmpty(),"identity invalidation removes old viewer data");
  CloudFragmentSaveViewerTest cloudOnly=new CloudFragmentSaveViewerTest();cloudOnly.screen=FARM;cloudOnly.farms.put(cloudOnly.selectedFarm,new Farm(cloudOnly.selectedFarm,false,true,true,""));cloudOnly.render();cloudOnly.find("查看存档内容").performClick();check(cloudOnly.viewerSource.equals("cloud"),"cloud-only farms default to viewing without downloading");
  check(cloudOnly.service.requests.stream().allMatch(r->r.op.equals("saveDetails")),"cloud-only viewer emits no sync/download/login request");
  System.out.println("PASS CloudFragmentSaveViewer: "+checks+" assertions, __COUNT__ exact production methods, synthetic JVM views and IPC");
 }
}
'''


def run_review():
    source = SOURCE.read_text(encoding="utf-8")
    methods = extract_methods(source)
    BUILD.mkdir(parents=True, exist_ok=True)
    java = BUILD / "CloudFragmentSaveViewerTest.java"
    java.write_text(HARNESS.replace("__METHODS__", methods).replace("__COUNT__", str(len(METHODS))), encoding="utf-8")
    subprocess.run([str(theme_test.JAVA / "javac.exe"), "--release", "11", "-encoding", "UTF-8", "-d", str(BUILD), str(java)], check=True, cwd=ROOT)
    result = subprocess.run([str(theme_test.JAVA / "java.exe"), "-cp", str(BUILD), "CloudFragmentSaveViewerTest"], check=True, cwd=ROOT, text=True, encoding="utf-8", capture_output=True)
    print(result.stdout.strip())
    assert 'if(VIEWER.equals(screen)){viewerLoading=false;viewerMessage=' in source, "Service disconnect must end viewer loading"
    record = {"passed": True, "assertions": int(re.search(r"(\d+) assertions", result.stdout).group(1)),
              "fragment_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
              "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "extracted_methods_sha256": hashlib.sha256(methods.encode()).hexdigest(),
              "method_count": len(METHODS), "methods": list(METHODS), "result": result.stdout.strip(),
              "scope": "Exact extracted production methods with fake JVM views/IPC; no Android rendering, network, real Steam, or device claims"}
    (BUILD / "result.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


class SaveViewerTests(unittest.TestCase):
    def test_actual_viewer_settings_confirmations_and_ipc(self):
        self.assertTrue(run_review()["passed"])


if __name__ == "__main__":
    unittest.main()
