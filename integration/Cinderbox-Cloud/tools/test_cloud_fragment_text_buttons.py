"""Run exact CloudFragment text-button helpers with production theme parsing.

Only the small helper methods are extracted verbatim into a JVM harness. This
does not instantiate the complete Fragment or claim Android rendering coverage.
Original APK assets supply both page and card color-role fixtures.
"""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import zipfile

import test_cloud_theme as theme_test


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "cloud-android/src/com/sync/cinderbox/cloud/CloudFragment.java"
BUILD = ROOT / "build/fragment-text-button-validation"


def helper_methods(source):
    methods = []
    for match in re.finditer(r"    private (?:Button|String|boolean) (?:textButton|cardTextButton|guardPrompt|canUseGuardCode)\(", source):
        start = match.start()
        opening = source.index("{", match.end())
        depth = 1
        end = opening + 1
        while depth:
            if source[end] == "{":
                depth += 1
            elif source[end] == "}":
                depth -= 1
            end += 1
        methods.append(source[start:end])
    if not methods:
        raise AssertionError("Production textButton helper not found")
    return "\n".join(methods)


STUBS = {
    **theme_test.STUBS,
    "android/view/View.java": """package android.view;
public class View {public interface OnClickListener {void onClick(View v);}}
""",
    "android/view/Gravity.java": """package android.view;
public class Gravity {public static final int START=8388611,CENTER_VERTICAL=16;}
""",
    "android/graphics/Color.java": """package android.graphics;
public class Color {public static final int TRANSPARENT=0;}
""",
    "android/widget/Button.java": """package android.widget;
public class Button extends android.view.View {public String title;public boolean protect;
 public OnClickListener listener;public int textColor,backgroundColor=1,gravity;
 public void setTextColor(int c){textColor=c;}public void setBackgroundColor(int c){backgroundColor=c;}
 public void setGravity(int g){gravity=g;} }
""",
}

HARNESS = r'''package com.sync.cinderbox.cloud;
import android.view.*;
import android.widget.Button;
import java.lang.reflect.*;
import java.nio.file.*;
import java.util.*;

public class CloudFragmentTextButtonTest {
 private CloudTheme theme;
 private String guardKind="",guardDetail="";
 static int checks;
 private Button button(String title,View.OnClickListener listener,boolean protect){
  Button b=new Button();b.title=title;b.listener=listener;b.protect=protect;return b;
 }
__HELPERS__
 static void check(boolean value,String why){checks++;if(!value)throw new AssertionError(why);}
 static double linear(int value){double s=value/255.;return s<=.04045?s/12.92:Math.pow((s+.055)/1.055,2.4);}
 static double luminance(int c){return .2126*linear((c>>>16)&255)+.7152*linear((c>>>8)&255)+.0722*linear(c&255);}
 static double contrast(int a,int b){double x=luminance(a),y=luminance(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05);}
 public static void main(String[] args)throws Exception {
  Method parse=CloudTheme.class.getDeclaredMethod("parse",String.class);parse.setAccessible(true);
  List<Path> files=new ArrayList<>();try(java.util.stream.Stream<Path> paths=Files.list(Path.of(args[0]))){paths.filter(p->p.toString().endsWith(".json")).forEach(files::add);}
  files.sort(Comparator.comparing(p->p.getFileName().toString().equals("bumblebee.json")?"":p.getFileName().toString()));
  CloudFragmentTextButtonTest f=new CloudFragmentTextButtonTest();int assets=0;
  for(Path path:files){String name=path.getFileName().toString();f.theme=(CloudTheme)parse.invoke(null,Files.readString(path));
   View.OnClickListener listener=v->{};Button page=f.textButton("page",listener);
   check(page.textColor==f.theme.color("app.icon"),name+": page text button uses app.icon");
   check(page.backgroundColor==0,name+": transparent page button");
   check(page.gravity==(Gravity.START|Gravity.CENTER_VERTICAL),name+": button alignment unchanged");
   check(page.listener==listener&&!page.protect&&"page".equals(page.title),name+": base button behavior unchanged");
   Method card=CloudFragmentTextButtonTest.class.getDeclaredMethod("cardTextButton",String.class,View.OnClickListener.class);card.setAccessible(true);
   Button inside=(Button)card.invoke(f,"card",listener);
   check(inside.textColor==f.theme.color("text.accent"),name+": existing card accent unchanged");
   check(inside.backgroundColor==0&&inside.gravity==page.gravity,name+": transparent card button/alignment unchanged");
   check(inside.listener==listener&&!inside.protect&&"card".equals(inside.title),name+": card base behavior unchanged");
   if(name.equals("default.json")||name.equals("default_light.json"))check(page.textColor==f.theme.color("text.accent"),name+": original default page appearance unchanged");
   if(name.equals("bumblebee.json")){check(page.textColor==0xff2e2e2e,"Bumblebee app.icon explicit dark foreground");check(contrast(page.textColor,f.theme.color("app.background"))>10,"Bumblebee page contrast exceeds 10:1");check(contrast(inside.textColor,f.theme.color("card.background"))>10,"Bumblebee card accent remains readable");}
   assets++;
  }
  check(assets==15,"all 15 original themes exercised");
  check(!f.canUseGuardCode(),"no verification request hides code switch");
  f.guardKind="DEVICE_CONFIRMATION";f.guardDetail="canUseCode=true";
  check(f.canUseGuardCode(),"mobile confirmation with fallback offers code switch");
  check(f.guardPrompt().contains("确认后会自动继续")&&f.guardPrompt().contains("改用 Steam Guard 验证码"),"mobile prompt explains automatic continuation and optional fallback");
  check(!f.guardPrompt().contains("canUseCode"),"mobile prompt does not expose protocol detail");
  f.guardDetail="canUseCode=false";
  check(!f.canUseGuardCode()&&!f.guardPrompt().contains("改用 Steam Guard 验证码"),"mobile confirmation without fallback hides code switch and suggestion");
  f.guardKind="DEVICE_CODE";f.guardDetail="previousCodeWasIncorrect=true";
  check(!f.canUseGuardCode()&&f.guardPrompt().contains("上次验证码不正确")&&f.guardPrompt().contains("Steam 手机应用"),"switching to app code removes mobile fallback and explains retry");
  f.guardKind="EMAIL_CODE";f.guardDetail="previousCodeWasIncorrect=false";
  check(!f.canUseGuardCode()&&f.guardPrompt().contains("邮箱")&&!f.guardPrompt().contains("上次验证码不正确"),"email code uses email instruction without stale app approval");
  f.guardKind="";f.guardDetail="canUseCode=true";
  check(!f.canUseGuardCode()&&!f.guardPrompt().contains("canUseCode"),"leaving verification hides stale switch and raw detail");
  f.guardKind="UNKNOWN";
  check(!f.canUseGuardCode()&&!f.guardPrompt().contains("UNKNOWN"),"unknown guard uses safe generic instruction");
  System.out.println("PASS CloudFragmentTextButtons: "+checks+" assertions, "+assets+" original APK themes, exact extracted helpers/page app.icon/card accent/default appearances");
 }
}
'''


def main():
    source = SOURCE.read_text(encoding="utf-8")
    helpers = helper_methods(source)
    src = BUILD / "src"
    for relative, content in STUBS.items():
        target = src / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    test = src / "com/sync/cinderbox/cloud/CloudFragmentTextButtonTest.java"
    test.parent.mkdir(parents=True, exist_ok=True)
    test.write_text(HARNESS.replace("__HELPERS__", helpers), encoding="utf-8")
    fixtures = BUILD / "fixtures"
    fixtures.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ROOT.parent / "Cinderbox-v0.8.1.apk") as apk:
        for name in apk.namelist():
            if name.startswith("assets/themes/") and name.endswith(".json"):
                (fixtures / Path(name).name).write_bytes(apk.read(name))
    subprocess.run([str(theme_test.JAVA / "javac.exe"), "--release", "11", "-encoding", "UTF-8", "-d", str(BUILD / "classes"), str(theme_test.SOURCE), *map(str, sorted(src.rglob("*.java")))], check=True, cwd=ROOT)
    subprocess.run([str(theme_test.JAVA / "java.exe"), "-cp", str(BUILD / "classes"), "com.sync.cinderbox.cloud.CloudFragmentTextButtonTest", str(fixtures)], check=True, cwd=ROOT)
    # All named card parents retain the card-specific helper, including dynamic backups.
    direct_card = re.findall(r"\b(?:a|c|g|r)\.addView\(textButton\(", source)
    assert not direct_card, "A card surface still uses the page text-button color"
    assert len(re.findall(r"\b(?:a|c|g|r)\.addView\((?:(?:guardCodeSwitch|guardApprove)=)?cardTextButton\(", source)) == 14, "Review changed card text-button call sites"
    assert 'b.putBoolean("useCode",true);if(send("approve",b,true))selectLoginMethod(LOGIN_GUARD);' in source, "Allowed code fallback must request useCode and open Guard without another credential login"
    assert 'guardCodeSwitch.setVisibility(approval&&canUseGuardCode()?View.VISIBLE:View.GONE)' in source, "Code switch must follow the active credential guard request"
    assert 'logout.setTextColor(theme.color("dialog.destructive"))' in source, "Logout destructive override must remain"
    print("PASS CloudFragmentTextButtonCallsites: 14 card call sites, three login choices, guard code fallback wiring and destructive logout override")
    (BUILD / "source-binding.json").write_text(json.dumps({"fragment_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(), "helpers_sha256": hashlib.sha256(helpers.encode()).hexdigest(), "theme_sha256": hashlib.sha256(theme_test.SOURCE.read_bytes()).hexdigest()}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
