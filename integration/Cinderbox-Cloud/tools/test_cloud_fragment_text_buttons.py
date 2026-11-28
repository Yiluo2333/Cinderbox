"""Execute exact Fragment palette/shape/button helpers against host themes.

The 15 original APK theme assets remain the color and dimension authority.
Small Android View doubles record production effects; this is not rendering QA.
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
    for match in re.finditer(r"    private (?:Button|String|boolean|int|Drawable|LinearLayout) (?:button|textButton|cardTextButton|card|guardPrompt|canUseGuardCode|uiColor|uiDrawable|dp)\(", source):
        start = match.start()
        opening = source.index("{", match.end())
        depth, end = 1, opening + 1
        while depth:
            depth += (source[end] == "{") - (source[end] == "}")
            end += 1
        methods.append(source[start:end])
    if len(methods) != 11:
        raise AssertionError("Review changed production helper set: " + str(len(methods)))
    return "\n".join(methods)


STUBS = {
    **theme_test.STUBS,
    "android/view/View.java": """package android.view;
public class View {public interface OnClickListener {void onClick(View v);}
 public android.graphics.drawable.Drawable background;public float elevation;public int[] padding;public Object layoutParams;
 public void setBackground(android.graphics.drawable.Drawable d){background=d;}public void setElevation(float e){elevation=e;}
 public void setPadding(int l,int t,int r,int b){padding=new int[]{l,t,r,b};}public void setLayoutParams(Object p){layoutParams=p;} }
""",
    "android/view/Gravity.java": """package android.view;
public class Gravity {public static final int START=8388611,CENTER_VERTICAL=16;}
""",
    "android/graphics/Color.java": """package android.graphics;
public class Color {public static final int TRANSPARENT=0;}
""",
    "android/graphics/Typeface.java": """package android.graphics;
public class Typeface {public static final int NORMAL=0;public static Typeface create(String n,int s){return new Typeface();}}
""",
    "android/graphics/drawable/GradientDrawable.java": """package android.graphics.drawable;
public class GradientDrawable extends Drawable {public enum Orientation {LEFT_RIGHT,BOTTOM_TOP,RIGHT_LEFT,TOP_BOTTOM}
 public Orientation orientation;public int[] colors;public int color,strokeWidth,strokeColor;public float radius;
 public GradientDrawable(){}public GradientDrawable(Orientation o,int[] c){orientation=o;colors=c;}
 public void setColor(int c){color=c;}public void setCornerRadius(float r){radius=r;}public void setStroke(int w,int c){strokeWidth=w;strokeColor=c;} }
""",
    "android/widget/LinearLayout.java": """package android.widget;
public class LinearLayout extends android.view.View {public final java.util.List<android.view.View> children=new java.util.ArrayList<>();public int orientation;
 public LinearLayout(android.content.Context c){}public void setOrientation(int v){orientation=v;}
 public void addView(android.view.View v,LayoutParams p){children.add(v);v.layoutParams=p;}
 public static class LayoutParams {public int width,height,topMargin,bottomMargin;public LayoutParams(int w,int h){width=w;height=h;}} }
""",
    "android/widget/Button.java": """package android.widget;
public class Button extends android.view.View {public String title;public OnClickListener listener;public int textColor,backgroundColor=1,gravity,minHeight,minimumHeight;public float textSize;public boolean allCaps;
 public Button(android.content.Context c){}public void setText(String s){title=s;}public void setAllCaps(boolean v){allCaps=v;}
 public void setTextSize(float n){textSize=n;}public void setTypeface(android.graphics.Typeface t){}
 public void setTextColor(int c){textColor=c;}public void setBackgroundColor(int c){backgroundColor=c;background=null;}
 public void setGravity(int g){gravity=g;}public void setMinHeight(int h){minHeight=h;}public void setMinimumHeight(int h){minimumHeight=h;}
 public void setOnClickListener(OnClickListener l){listener=l;} }
""",
}

HARNESS = r'''package com.sync.cinderbox.cloud;
import android.view.*;import android.widget.*;import android.graphics.*;import android.graphics.drawable.*;
import java.lang.reflect.*;import java.nio.file.*;import java.util.*;
public class CloudFragmentTextButtonTest {
 private CloudTheme theme;private android.content.Context context;private String guardKind="",guardDetail="";
 private final List<Button> guarded=new ArrayList<>();static int checks;
 private android.content.Context requireContext(){return context;}
__HELPERS__
 static void check(boolean value,String why){checks++;if(!value)throw new AssertionError(why);}
 static double linear(int value){double s=value/255.;return s<=.04045?s/12.92:Math.pow((s+.055)/1.055,2.4);}
 static double luminance(int c){return .2126*linear((c>>>16)&255)+.7152*linear((c>>>8)&255)+.0722*linear(c&255);}
 static double contrast(int a,int b){double x=luminance(a),y=luminance(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05);}
 public static void main(String[] args)throws Exception {
  Method parse=CloudTheme.class.getDeclaredMethod("parse",String.class);parse.setAccessible(true);
  List<Path> files=new ArrayList<>();try(java.util.stream.Stream<Path> paths=Files.list(Path.of(args[0]))){paths.filter(p->p.toString().endsWith(".json")).forEach(files::add);}
  files.sort(Comparator.comparing(Path::toString));CloudFragmentTextButtonTest f=new CloudFragmentTextButtonTest();int assets=0;
  f.context=new android.app.Activity(Path.of(args[0]).toFile(),"default");
  for(Path path:files){String name=path.getFileName().toString();f.theme=(CloudTheme)parse.invoke(null,Files.readString(path));
   for(String role:new String[]{"app.background","app.icon","text.primary","text.secondary","text.accent","card.background","card.text","card.textSecondary","card.stroke","button.background","button.text","dialog.background","dialog.text","dialog.button","dialog.destructive","status.warning"})
    check(f.uiColor(role)==f.theme.color(role),name+": exact host color role "+role);
   View.OnClickListener listener=v->{};Button page=f.textButton("page",listener),inside=f.cardTextButton("card",listener);
   check(page.textColor==f.theme.color("app.icon"),name+": page text button uses host page icon color");
   check(inside.textColor==f.theme.color("text.accent"),name+": card text button uses host card accent");
   check(page.backgroundColor==0&&inside.backgroundColor==0,name+": page and card text buttons remain transparent");
   check(page.gravity==(Gravity.START|Gravity.CENTER_VERTICAL)&&inside.gravity==page.gravity,name+": text buttons retain start alignment");
   check(page.listener==listener&&inside.listener==listener&&!f.guarded.contains(page)&&!f.guarded.contains(inside),name+": text-button actions retain behavior without a new busy lock");
   LinearLayout parent=new LinearLayout(f.context),normal=f.card(parent),outlined=f.card(parent,true);GradientDrawable card=(GradientDrawable)normal.background,outline=(GradientDrawable)outlined.background;
   check(parent.children.size()==2&&parent.children.get(0)==normal&&normal.orientation==1,name+": actual card helper creates native vertical child containers");
   check(card.color==f.theme.color("card.background")&&outline.color==card.color,name+": normal and outlined cards use host card surface");
   check(card.radius==f.dp(f.theme.number("card.cornerRadius",12))&&outline.radius==card.radius,name+": card radius follows host theme");
   check(card.strokeWidth==0,name+": ordinary cards have no extra border like host pages");
   check(outline.strokeWidth==f.dp(Math.max(1,f.theme.number("card.strokeWidth",2)))&&outline.strokeColor==f.theme.color("card.stroke"),name+": login outline remains explicit and follows host theme");
   check(normal.elevation==f.dp(f.theme.number("card.elevation",0)),name+": card elevation follows host theme");
   check(Arrays.equals(normal.padding,new int[]{f.dp(16),f.dp(12),f.dp(16),f.dp(12)}),name+": host-sized card content padding");
   Button filled=f.button("primary",listener,true);GradientDrawable fill=(GradientDrawable)filled.background;
   check(fill.color==f.theme.color("button.background")&&filled.textColor==f.theme.color("button.text"),name+": filled button uses host button colors");
   check(fill.radius==f.dp(f.theme.number("button.cornerRadius",28)),name+": primary button uses host capsule radius");
   check(filled.textSize==14&&!filled.allCaps&&filled.minHeight==f.dp(48)&&filled.minimumHeight==f.dp(48),name+": primary button retains readable native touch target");
   check(filled.listener==listener&&f.guarded.contains(filled),name+": protected primary action keeps its busy guard");
   if(name.equals("default.json")){check(f.uiColor("app.background")==0xff1a1e25&&card.color==0xff2a303a&&fill.color==0xffffd369,name+": default colors match host screenshot samples");check(card.radius==f.dp(12)&&fill.radius==f.dp(28),name+": default round cards and capsule buttons match host shapes");}
   if(name.equals("default_light.json"))check(f.uiColor("app.background")==0xfffaf9f6&&card.color==0xfff2f1ed,name+": light mode follows original host instead of a forced dark or parchment palette");
   if(name.equals("default.json")||name.equals("bumblebee.json")){check(contrast(page.textColor,f.uiColor("app.background"))>=4.5,name+": host page icon remains readable");check(contrast(inside.textColor,card.color)>=4.5,name+": mixed page/card theme keeps card actions readable");}
   assets++;
  }
  check(assets==15,"all 15 original host theme assets exercised");
  f.theme=(CloudTheme)parse.invoke(null,"{\"id\":\"custom\",\"isDark\":false,\"card\":{\"cornerRadius\":19,\"strokeWidth\":0,\"elevation\":3},\"button\":{\"cornerRadius\":23},\"gradient\":{\"start\":\"#123456\",\"end\":\"#654321\",\"angle\":90}}");
  GradientDrawable gradient=(GradientDrawable)f.uiDrawable("app.background",0);check(gradient.colors.length==2&&gradient.colors[0]==0xff123456&&gradient.colors[1]==0xff654321&&gradient.orientation==GradientDrawable.Orientation.BOTTOM_TOP,"host background gradient is preserved");
  LinearLayout custom=f.card(new LinearLayout(f.context)),customOutline=f.card(new LinearLayout(f.context),true);check(((GradientDrawable)custom.background).radius==f.dp(19)&&custom.elevation==f.dp(3),"custom host card radius and elevation are honored");
  check(((GradientDrawable)customOutline.background).strokeWidth==f.dp(1),"three requested login outlines remain visible when theme ordinary stroke width is zero");
  check(((GradientDrawable)f.button("custom",v->{},false).background).radius==f.dp(23),"custom host button radius is honored");
  check(!f.canUseGuardCode(),"no verification request hides code switch");f.guardKind="DEVICE_CONFIRMATION";f.guardDetail="canUseCode=true";
  check(f.canUseGuardCode(),"mobile confirmation with fallback offers code switch");check(f.guardPrompt().contains("确认后会自动继续")&&f.guardPrompt().contains("改用验证码"),"mobile prompt explains automatic continuation and optional fallback");check(!f.guardPrompt().contains("canUseCode"),"mobile prompt hides protocol detail");
  f.guardDetail="canUseCode=false";check(!f.canUseGuardCode()&&!f.guardPrompt().contains("改用验证码"),"unsupported fallback stays hidden");
  f.guardKind="DEVICE_CODE";f.guardDetail="previousCodeWasIncorrect=true";check(!f.canUseGuardCode()&&f.guardPrompt().contains("上次验证码不正确")&&f.guardPrompt().contains("Steam 手机应用"),"app code explains retry without mobile approval fallback");
  f.guardKind="EMAIL_CODE";f.guardDetail="previousCodeWasIncorrect=false";check(!f.canUseGuardCode()&&f.guardPrompt().contains("邮箱")&&!f.guardPrompt().contains("上次验证码不正确"),"email code has current email instruction");
  f.guardKind="";f.guardDetail="canUseCode=true";check(!f.canUseGuardCode()&&!f.guardPrompt().contains("canUseCode"),"leaving verification clears raw detail");f.guardKind="UNKNOWN";check(!f.canUseGuardCode()&&!f.guardPrompt().contains("UNKNOWN"),"unknown guard uses generic instruction");
  System.out.println("PASS CloudFragmentTextButtons: "+checks+" assertions, "+assets+" original host theme fixtures, exact palette/gradient/native shapes and text-button behavior");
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
    result = subprocess.run([str(theme_test.JAVA / "java.exe"), "-cp", str(BUILD / "classes"), "com.sync.cinderbox.cloud.CloudFragmentTextButtonTest", str(fixtures)], check=True, cwd=ROOT, text=True, encoding="utf-8", capture_output=True)
    print(result.stdout.strip())
    assert not re.findall(r"\b(?:a|c|g|r|setup|transfer)\.addView\(textButton\(", source), "A card surface still uses page text-button color"
    assert len(re.findall(r"\b(?:a|c|g|r|setup|transfer)\.addView\((?:(?:guardCodeSwitch|guardApprove)=)?cardTextButton\(", source)) == 15, "Review changed card text-button call sites"
    assert 'b.putBoolean("useCode",true);if(send("approve",b,true))selectLoginMethod(LOGIN_GUARD);' in source
    assert 'guardCodeSwitch.setVisibility(approval&&canUseGuardCode()?View.VISIBLE:View.GONE)' in source
    assert 'logout.setTextColor(uiColor("dialog.destructive"))' in source
    assert 'loginOption(String title,String detail,String method){LinearLayout c=card(page,true);' in source, "Only login choices explicitly request outlines"
    assert 'page.setPadding(dp(16),dp(16),dp(16),dp(24))' in source, "Align native header row with 16dp host top inset"
    assert 'uiDrawable("dialog.background",theme.number("dialog.cornerRadius",28))' in source, "Dialog corner radius must follow host"
    assert 'companionDark' not in source and '0xffd4a574' not in source, "No independent Companion palette remains"
    print("PASS CloudFragmentTextButtonCallsites: 15 card call sites, three outlined login choices, host header inset and themed dialog")
    record = {"passed": True, "assertions": int(re.search(r"(\d+) assertions", result.stdout).group(1)),
              "fragment_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
              "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "helpers_sha256": hashlib.sha256(helpers.encode()).hexdigest(),
              "theme_sha256": hashlib.sha256(theme_test.SOURCE.read_bytes()).hexdigest(),
              "result": result.stdout.strip(), "scope": "Exact extracted production helpers with View doubles and original host theme assets; no Android rendering or Steam claims. Host palette is preserved, including inherited light-theme accent contrast."}
    (BUILD / "source-binding.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
