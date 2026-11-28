"""Exercise exact production login-page methods with deterministic JVM views.

The harness compiles extracted production render/navigation/action/status methods.
Views and IPC are explicit fakes; this is neither Android rendering nor Steam E2E.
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
BUILD = ROOT / "build/fragment-login-validation"
METHODS = ("renderLogin", "openLogin", "validLoginMethod", "isCredentialMethod",
           "loginMethodTitle", "selectLoginMethod", "startQrLogin",
           "startPasswordLogin", "submitGuardCode", "confirmMobileApproval",
           "switchToGuardCode", "isCodeChallenge", "updateGuardViews",
           "handleBack", "guardPrompt", "canUseGuardCode", "clearSensitive",
           "receiveStatus")


def extract_methods(source):
    output = []
    for name in METHODS:
        match = re.search(r"    (?:private|public) (?:static )?[\w<>]+ " + name + r"\(", source)
        if not match:
            raise AssertionError("Missing production method: " + name)
        opening = source.index("{", match.end())
        depth, end = 1, opening + 1
        while depth:
            if source[end] == "{":
                depth += 1
            elif source[end] == "}":
                depth -= 1
            end += 1
        output.append(source[match.start():end])
    return "\n".join(output)


HARNESS = r'''import java.util.*;
public class CloudFragmentLoginMethodsTest {
 static final String LIST="list",LOGIN="login",LOGIN_CHOOSE="choose",LOGIN_QR="qr",LOGIN_APPROVE="approve",LOGIN_GUARD="guard";
 String screen=LIST,loginMethod=LOGIN_CHOOSE,guardKind="",guardDetail="",note="ready",account="unbound",steamId="",boundAccount="unbound",queue="",scheduler="";
 boolean qrWanted,authenticated,busy,connected=true,listLoading,sendAccepted=true;
 LinearLayout page,guardCard,guardCodeControls;TextView loginStatus,guardStatus;
 EditText username,password,guard;Button guardApprove,guardCodeSwitch;ImageView qrImage;
 Map<Long,Object> pending=new HashMap<>();Map<String,Object> latest=new HashMap<>();
 List<Request> requests=new ArrayList<>();Bundle sentSource;String lastToast="";int renders,qrClears,qrShown,refreshes,saves;
 static int checks;
 static class View {static final int VISIBLE=0,GONE=8;int visibility=VISIBLE;interface OnClickListener{void onClick(View v);}void setVisibility(int v){visibility=v;}}
 static class TextView extends View {String text="";void setText(String t){text=t;}}
 static class EditText extends TextView {String getText(){return text;}}
 static class Button extends TextView {boolean protect;View.OnClickListener click;void performClick(){click.onClick(this);}}
 static class LinearLayout extends View {List<View> children=new ArrayList<>();LinearLayout(){}LinearLayout(Object c){}void setOrientation(int o){}void addView(View v){children.add(v);}void addView(View v,LayoutParams p){children.add(v);}static class LayoutParams {int gravity,topMargin,bottomMargin;LayoutParams(int a,int b){}}}
 static class ImageView extends View {ImageView(Object c){}static class ScaleType {static final int FIT_CENTER=1;}void setAdjustViewBounds(boolean b){}void setScaleType(int t){}void setSaveEnabled(boolean b){}void setContentDescription(String s){}}
 static class InputType {static final int TYPE_CLASS_TEXT=1,TYPE_TEXT_VARIATION_VISIBLE_PASSWORD=2,TYPE_TEXT_VARIATION_PASSWORD=4,TYPE_TEXT_FLAG_CAP_CHARACTERS=8;}
 static class Gravity {static final int CENTER_HORIZONTAL=1;}
 static class Bundle {Map<String,Object> values=new HashMap<>();Bundle(){}Bundle(Bundle b){values.putAll(b.values);}void putString(String k,String v){values.put(k,v);}void putBoolean(String k,boolean v){values.put(k,v);}String getString(String k,String d){Object v=values.get(k);return v instanceof String?(String)v:d;}boolean getBoolean(String k,boolean d){Object v=values.get(k);return v instanceof Boolean?(Boolean)v:d;}boolean containsKey(String k){return values.containsKey(k);}void remove(String k){values.remove(k);}}
 static class Request {String op;Bundle data;Request(String o,Bundle d){op=o;data=new Bundle(d);}}
 Object requireContext(){return this;}int dp(int n){return n;}
 TextView text(LinearLayout p,String s,int n,String role){return text(p,s,n,role,false);}TextView text(LinearLayout p,String s,int n,String role,boolean bold){TextView t=new TextView();t.text=s;p.addView(t);return t;}
 LinearLayout card(LinearLayout p){LinearLayout c=new LinearLayout();p.addView(c);return c;}
 List<Button> guarded=new ArrayList<>();
 Button button(String s,View.OnClickListener l,boolean protect){Button b=new Button();b.text=s;b.click=l;b.protect=protect;if(protect)guarded.add(b);return b;}
 Button textButton(String s,View.OnClickListener l){return button(s,l,false);}Button cardTextButton(String s,View.OnClickListener l){return button(s,l,false);}
 EditText edit(LinearLayout p,String hint,int type){EditText e=new EditText();p.addView(e);return e;}
 void saveScroll(){saves++;}void toast(String s){lastToast=s;}void clearQr(){qrClears++;if(qrImage!=null)qrImage.setVisibility(View.GONE);}
 void navigate(String s){clearSensitive();screen=s;if(LOGIN.equals(s))render();}
 void render(){renders++;clearSensitive();username=null;password=null;guard=null;qrImage=null;guardCard=null;guardCodeControls=null;guardApprove=null;guardCodeSwitch=null;guardStatus=null;loginStatus=null;guarded.clear();page=new LinearLayout();if(LOGIN.equals(screen))renderLogin();}
 Bundle base(){Bundle b=new Bundle();b.putString("platform","desktop");return b;}
 boolean send(String op,Bundle b,boolean tracked){sentSource=b;if(sendAccepted){requests.add(new Request(op,b));if("qr".equals(op))qrWanted=true;}return sendAccepted;}
 void invalidate(){}void dismissDialogs(){}void refreshList(){refreshes++;}void showQr(String s){qrShown++;}void updateStatus(){updateGuardViews();}
__METHODS__
 static void check(boolean value,String why){checks++;if(!value)throw new AssertionError(why);}
 static void collect(View v,List<Button> buttons){if(v instanceof Button)buttons.add((Button)v);if(v instanceof LinearLayout)for(View c:((LinearLayout)v).children)collect(c,buttons);}
 Button find(String title){List<Button> all=new ArrayList<>();collect(page,all);return all.stream().filter(b->b.text.equals(title)).findFirst().orElseThrow(()->new AssertionError("Missing button "+title));}
 boolean has(String title){List<Button> all=new ArrayList<>();collect(page,all);return all.stream().anyMatch(b->b.text.equals(title));}
 Request last(){return requests.get(requests.size()-1);}
 Bundle status(String kind,String detail){Bundle b=new Bundle();b.putString("guard",kind);b.putString("guardDetail",detail);return b;}
 void start(String method){openLogin();selectLoginMethod(method);username.setText(" synthetic-account ");password.setText(" synthetic-secret " );find("登录").performClick();}
 public static void main(String[] args){
  CloudFragmentLoginMethodsTest f=new CloudFragmentLoginMethodsTest();
  f.openLogin();check(f.screen.equals(LOGIN)&&f.loginMethod.equals(LOGIN_CHOOSE),"opening login selects the method chooser");
  check(f.requests.isEmpty(),"opening login sends no authentication request");
  check(f.has("二维码")&&f.has("账号密码 + Approve")&&f.has("账号密码 + Guard"),"chooser contains exactly named three methods");
  check(!f.has("生成 / 刷新二维码")&&!f.has("登录")&&f.guardCard==null,"chooser has no implicit QR, credentials, or mixed guard form");
  f.find("二维码").performClick();check(f.loginMethod.equals(LOGIN_QR)&&f.requests.isEmpty(),"selecting QR only enters its page");
  check(f.qrImage!=null&&f.qrImage.visibility==View.GONE&&f.guardCard==null,"QR starts hidden and has no guard panel");
  check(f.find("生成 / 刷新二维码").protect,"explicit QR action retains busy protection");f.find("生成 / 刷新二维码").performClick();
  check(f.requests.size()==1&&f.last().op.equals("qr")&&f.last().data.getBoolean("refresh",false),"explicit QR action requests a new QR");
  Bundle qr=f.status("","");qr.putString("qr","synthetic-qr");f.receiveStatus(qr);check(f.qrShown==1,"QR shown only after explicit request");
  check(f.handleBack()&&f.loginMethod.equals(LOGIN_CHOOSE)&&f.screen.equals(LOGIN),"Back from QR first returns to method chooser");
  check(!f.qrWanted&&f.requests.size()==1,"Back clears QR intent without starting another login");
  f.receiveStatus(qr);check(f.qrShown==1,"late QR event is ignored on chooser");
  check(f.handleBack()&&f.screen.equals(LIST)&&!f.handleBack(),"Back from chooser returns to saves, then host handles Back");
  for(String method:new String[]{LOGIN_APPROVE,LOGIN_GUARD}){
   f.openLogin();int before=f.requests.size();f.find(method.equals(LOGIN_APPROVE)?"账号密码 + Approve":"账号密码 + Guard").performClick();
   check(f.loginMethod.equals(method)&&f.requests.size()==before,method+": selection never sends credentials");
   check(f.username!=null&&f.password!=null&&f.qrImage==null&&f.guardCard.visibility==View.GONE,method+": independent credential form and idle guard hidden");
   check(f.find("登录").protect,method+": explicit login retains busy protection");f.find("登录").performClick();
   check(f.requests.size()==before&&f.lastToast.contains("账号与密码"),method+": blank fields do not authenticate");
   f.username.setText(" synthetic-account " );f.password.setText(" synthetic-secret " );f.find("登录").performClick();
   check(f.last().op.equals("login")&&f.last().data.getString("loginMethod","").equals(method),method+": selected mode crosses IPC with credentials");
   check(f.last().data.getString("username","").equals("synthetic-account")&&f.last().data.getString("password","").equals(" synthetic-secret "),method+": trims account but preserves password bytes");
   check(f.password.getText().isEmpty()&&!f.sentSource.containsKey("password")&&!f.sentSource.containsKey("username"),method+": sensitive field and temporary bundle are scrubbed");
   check(f.guardCard.visibility==View.GONE,method+": no premature verification controls before a live challenge");
   f.username.setText("currently typing");f.password.setText("draft password");int renders=f.renders;f.receiveStatus(f.status("DEVICE_CODE","previousCodeWasIncorrect=false"));
   check(f.renders==renders&&f.username.getText().equals("currently typing")&&f.password.getText().equals("draft password"),method+": status updates preserve typed credentials");
   if(method.equals(LOGIN_APPROVE)){
    check(f.guardCard.visibility==View.GONE,"Approve form never shows a code challenge");int old=f.requests.size();f.guard.setText("SHOULD-NOT-SEND");f.submitGuardCode();check(f.requests.size()==old,"Approve form cannot submit another mode's code challenge");
    f.selectLoginMethod(LOGIN_GUARD);check(f.requests.size()==old,"selecting Guard to continue a current code challenge does not restart login");
   }
   check(f.guardCard.visibility==View.VISIBLE&&f.guardCodeControls.visibility==View.VISIBLE&&f.guardApprove.visibility==View.GONE&&f.guardCodeSwitch.visibility==View.GONE,method+": Guard form exposes current code controls");
   check(f.find("提交验证码").protect,method+": guard submission retains busy protection");int count=f.requests.size();f.guard.setText("   ");f.submitGuardCode();check(f.requests.size()==count,method+": blank code blocked");
   f.guard.setText(" AB123 " );f.find("提交验证码").performClick();check(f.last().op.equals("guard")&&f.last().data.getString("code","").equals("AB123")&&f.guard.getText().isEmpty()&&!f.sentSource.containsKey("code"),method+": code explicitly submitted and scrubbed");
   f.receiveStatus(f.status("EMAIL_CODE","previousCodeWasIncorrect=true"));check(f.guardCodeControls.visibility==View.VISIBLE&&f.guardStatus.text.contains("邮箱")&&f.guardStatus.text.contains("不正确"),method+": email retry challenge displayed accurately");
   f.receiveStatus(f.status("",""));check(f.guardCard.visibility==View.GONE,method+": completed or failed challenge clears controls");
  }
  f.start(LOGIN_APPROVE);f.receiveStatus(f.status("DEVICE_CONFIRMATION","canUseCode=false"));
  check(f.guardCard.visibility==View.VISIBLE&&f.guardCodeControls.visibility==View.GONE&&f.guardApprove.visibility==View.VISIBLE&&f.guardCodeSwitch.visibility==View.GONE,"Approve only shows mobile approval controls");
  check(f.guardStatus.text.contains("确认后会自动继续"),"Approve explains automatic continuation");
  int count=f.requests.size();f.guard.setText("SHOULD-NOT-SEND");f.submitGuardCode();f.switchToGuardCode();check(f.requests.size()==count,"code submission and fallback blocked without challenge support");
  f.find("已在 Steam 应用确认").performClick();check(f.last().op.equals("approve")&&!f.last().data.getBoolean("useCode",true),"optional approval hint uses mobile approval command");
  f.receiveStatus(f.status("DEVICE_CONFIRMATION","canUseCode=true"));check(f.guardCodeSwitch.visibility==View.VISIBLE,"legacy AUTO challenge can expose an explicit allowed code fallback");
  f.find("改用 Steam Guard 验证码").performClick();check(f.last().op.equals("approve")&&f.last().data.getBoolean("useCode",false)&&f.loginMethod.equals(LOGIN_GUARD),"allowed code fallback requests useCode and enters Guard without another login");
  f.selectLoginMethod(LOGIN_GUARD);check(f.guardKind.equals("DEVICE_CONFIRMATION")&&f.password.getText().isEmpty()&&!f.qrWanted&&f.guardCard.visibility==View.GONE,"switching method clears secrets and QR intent, preserves cached challenge, and hides mismatched controls");
  f.receiveStatus(f.status("DEVICE_CONFIRMATION","canUseCode=true"));check(f.guardCard.visibility==View.GONE,"Guard form never exposes approval controls");
  f.receiveStatus(qr);check(f.qrShown==1,"late QR ignored on password page");
  f.receiveStatus(f.status("DEVICE_CODE","previousCodeWasIncorrect=false"));f.sendAccepted=false;f.username.setText("synthetic-account");f.password.setText("synthetic-secret");count=f.requests.size();f.startPasswordLogin();check(f.requests.size()==count&&f.password.getText().isEmpty()&&f.guardKind.equals("DEVICE_CODE"),"failed IPC dispatch scrubs password and preserves the live cached challenge");
  f.selectLoginMethod(LOGIN_QR);count=f.requests.size();f.startPasswordLogin();f.submitGuardCode();f.confirmMobileApproval();check(f.requests.size()==count,"QR page cannot dispatch credential or guard actions");
  f.openLogin();f.receiveStatus(qr);check(f.qrShown==1&&f.requests.size()==count,"reopening always returns chooser and never starts or displays a QR");
  CloudFragmentLoginMethodsTest resume=new CloudFragmentLoginMethodsTest();resume.start(LOGIN_GUARD);resume.receiveStatus(resume.status("DEVICE_CODE","previousCodeWasIncorrect=false"));count=resume.requests.size();
  check(resume.guardCard.visibility==View.VISIBLE,"live Guard challenge is initially visible");resume.guard.setText("discard on navigation");resume.handleBack();
  check(resume.loginMethod.equals(LOGIN_CHOOSE)&&resume.guardKind.equals("DEVICE_CODE")&&resume.guardCard==null&&resume.requests.size()==count,"Back to chooser retains the service challenge without an auth request");resume.selectLoginMethod(LOGIN_GUARD);
  check(resume.guardCodeControls.visibility==View.VISIBLE&&resume.guard.getText().isEmpty()&&resume.requests.size()==count,"reselecting Guard restores verification with cleared sensitive input and no fresh login");
  resume.guard.setText("RESUME1");resume.submitGuardCode();check(resume.last().op.equals("guard")&&resume.last().data.getString("code","").equals("RESUME1"),"Guard can be submitted after Back and reselection");
  resume.receiveStatus(resume.status("EMAIL_CODE","previousCodeWasIncorrect=false"));resume.navigate(LIST);resume.openLogin();count=resume.requests.size();resume.selectLoginMethod(LOGIN_GUARD);
  check(resume.guardCodeControls.visibility==View.VISIBLE&&resume.guardStatus.text.contains("邮箱")&&resume.requests.size()==count,"leaving and reopening login restores the cached email challenge");
  resume.guard.setText("RESUME2");resume.submitGuardCode();check(resume.last().data.getString("code","").equals("RESUME2"),"Guard can be submitted after leaving and reopening");
  CloudFragmentLoginMethodsTest recreated=new CloudFragmentLoginMethodsTest();recreated.openLogin();recreated.receiveStatus(recreated.status("DEVICE_CODE","previousCodeWasIncorrect=false"));recreated.selectLoginMethod(LOGIN_GUARD);
  check(recreated.guardCodeControls.visibility==View.VISIBLE&&recreated.requests.isEmpty(),"new Fragment can restore the cached Guard challenge without a local request flag");
  recreated.guard.setText("RESUME3");recreated.submitGuardCode();check(recreated.last().op.equals("guard")&&recreated.last().data.getString("code","").equals("RESUME3"),"new Fragment can submit its restored challenge");
  count=recreated.requests.size();recreated.selectLoginMethod(LOGIN_APPROVE);check(recreated.guardCard.visibility==View.GONE,"selecting Approve hides the active Guard challenge");recreated.confirmMobileApproval();check(recreated.requests.size()==count,"mismatched Approve form cannot confirm Guard challenge");
  recreated.selectLoginMethod(LOGIN_QR);recreated.submitGuardCode();recreated.confirmMobileApproval();check(recreated.guardCard==null&&recreated.requests.size()==count,"QR cannot display or submit any cached Guard challenge");
  recreated.selectLoginMethod(LOGIN_GUARD);Bundle failed=recreated.status("","");failed.putString("message","LOGIN_FAILED: expired");recreated.receiveStatus(failed);
  check(recreated.guardCard.visibility==View.GONE&&recreated.guardCodeControls.visibility==View.GONE,"runtime error clears cached verification controls");recreated.guard.setText("SHOULD-NOT-SEND");recreated.submitGuardCode();check(recreated.requests.size()==count,"expired challenge cannot submit a code");
  recreated.openLogin();recreated.receiveStatus(recreated.status("DEVICE_CONFIRMATION","canUseCode=false"));recreated.selectLoginMethod(LOGIN_APPROVE);
  check(recreated.guardApprove.visibility==View.VISIBLE&&recreated.guardCodeControls.visibility==View.GONE,"new Fragment can restore the cached approval challenge in Approve only");
  recreated.confirmMobileApproval();check(recreated.last().op.equals("approve")&&!recreated.last().data.getBoolean("useCode",true),"restored approval can accept the optional confirmation hint");
  recreated.selectLoginMethod(LOGIN_GUARD);count=recreated.requests.size();recreated.confirmMobileApproval();check(recreated.guardCard.visibility==View.GONE&&recreated.requests.size()==count,"selecting Guard hides and blocks the active approval challenge");
  check(validLoginMethod(LOGIN_CHOOSE)&&validLoginMethod(LOGIN_QR)&&validLoginMethod(LOGIN_APPROVE)&&validLoginMethod(LOGIN_GUARD)&&!validLoginMethod("invalid"),"only supported nonsecret methods can be restored");
  System.out.println("PASS CloudFragmentLoginMethods: "+checks+" assertions, 18 exact production methods, synthetic JVM views and IPC");
 }
}
'''


def run_review():
    source = SOURCE.read_text(encoding="utf-8")
    methods = extract_methods(source)
    BUILD.mkdir(parents=True, exist_ok=True)
    java = BUILD / "CloudFragmentLoginMethodsTest.java"
    java.write_text(HARNESS.replace("__METHODS__", methods), encoding="utf-8")
    subprocess.run([str(theme_test.JAVA / "javac.exe"), "--release", "11", "-encoding", "UTF-8", "-d", str(BUILD), str(java)], check=True, cwd=ROOT)
    result = subprocess.run([str(theme_test.JAVA / "java.exe"), "-cp", str(BUILD), "CloudFragmentLoginMethodsTest"], check=True, cwd=ROOT, text=True, encoding="utf-8", capture_output=True)
    print(result.stdout.strip())
    assert "passwordMode" not in source, "Old two-way login toggle must be removed"
    assert "loginRequested" not in source, "A cached live challenge must never depend on a lost local request flag"
    assert 'state.putString("loginMethod",loginMethod)' in source
    assert 'state.getString("loginMethod",LOGIN_CHOOSE)' in source
    assert 'if(refreshButton!=null)refreshButton.setEnabled(connected&&!listLoading);for(Button b:guarded){b.setEnabled(connected&&!busy);' in source, "Existing busy and connection gating must remain"
    record = {"passed": True, "assertions": int(re.search(r"(\d+) assertions", result.stdout).group(1)), "fragment_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
              "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "extracted_methods_sha256": hashlib.sha256(methods.encode()).hexdigest(),
              "method_count": len(METHODS), "methods": list(METHODS), "result": result.stdout.strip(),
              "scope": "Exact extracted production methods with fake JVM views/IPC; no Android rendering, network, real Steam, or device claims"}
    (BUILD / "result.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


class LoginMethodTests(unittest.TestCase):
    def test_actual_login_render_navigation_actions_and_status(self):
        self.assertTrue(run_review()["passed"])


if __name__ == "__main__":
    unittest.main()
