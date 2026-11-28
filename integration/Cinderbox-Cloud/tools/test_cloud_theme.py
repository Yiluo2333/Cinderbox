"""Dedicated CloudTheme compatibility checks; does not touch the shared harness.

Compiles production source against android.jar, then executes it with minimal
Android test doubles. Original APK theme assets remain the fixture authority.
"""
import json
import os
from pathlib import Path
import struct
import subprocess
import zipfile


ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
JAVA = WORKSPACE / ".tools/jdk-17.0.21.1+2/bin"
ANDROID = WORKSPACE / ".tools/android-sdk/platforms/android-35/android.jar"
SOURCE = ROOT / "cloud-android/src/com/sync/cinderbox/cloud/CloudTheme.java"
BUILD = ROOT / "build/theme-validation"

STUBS = {
    "android/content/SharedPreferences.java": """package android.content;
public interface SharedPreferences { String getString(String key,String fallback); }
""",
    "android/util/DisplayMetrics.java": """package android.util;
public class DisplayMetrics { public float density=2.5f; }
""",
    "android/content/res/Resources.java": """package android.content.res;
public class Resources { public android.util.DisplayMetrics getDisplayMetrics(){return new android.util.DisplayMetrics();} }
""",
    "android/content/res/AssetManager.java": """package android.content.res;
import java.io.*;
public class AssetManager { final File root; public AssetManager(File root){this.root=root;}
 public String[] list(String path){return new File(root,path).list();}
 public InputStream open(String path)throws IOException{return new FileInputStream(new File(root,path));} }
""",
    "android/content/Context.java": """package android.content;
import java.io.File;import android.content.res.*;
public class Context {public static final int MODE_PRIVATE=0;final File root;
 public Context(File root){this.root=root;} public AssetManager getAssets(){return new AssetManager(root);}
 public Resources getResources(){return new Resources();}
 public SharedPreferences getSharedPreferences(String name,int mode){throw new AssertionError();} }
""",
    "android/app/Activity.java": """package android.app;
import java.io.File;import android.content.*;
public class Activity extends Context {public String saved;
 public Activity(File root,String saved){super(root);this.saved=saved;}
 public SharedPreferences getSharedPreferences(String name,int mode){
  if(!name.equals("cinderbox_launcher")||mode!=0)throw new AssertionError("preference source");
  return (key,fallback)->{if(!key.equals("app_theme"))throw new AssertionError("preference key");return saved==null?fallback:saved;};} }
""",
    "android/os/Environment.java": """package android.os;
public class Environment {public static java.io.File directory;
 public static java.io.File getExternalStorageDirectory(){return directory;} }
""",
    "android/graphics/drawable/Drawable.java": """package android.graphics.drawable;public class Drawable {}""",
    "android/graphics/drawable/GradientDrawable.java": """package android.graphics.drawable;
public class GradientDrawable extends Drawable {
 public enum Orientation {LEFT_RIGHT,BOTTOM_TOP,RIGHT_LEFT,TOP_BOTTOM}
 public Orientation orientation;public int[] colors;public int color;public float radius;
 public GradientDrawable(){} public GradientDrawable(Orientation o,int[] c){orientation=o;colors=c;}
 public void setColor(int c){color=c;} public void setCornerRadius(float r){radius=r;} }
""",
}

HARNESS = r'''package com.sync.cinderbox.cloud;
import android.app.Activity;
import android.graphics.drawable.GradientDrawable;
import android.os.Environment;
import java.io.*;
import java.lang.reflect.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

public final class CloudThemeTest {
 static int checks;
 static Method parse;
 static CloudTheme theme(String source)throws Exception {
  try{return (CloudTheme)parse.invoke(null,source);}
  catch(InvocationTargetException e){throw (Exception)e.getCause();}
 }
 static void check(boolean ok,String why){checks++;if(!ok)throw new AssertionError(why);}
 static void color(CloudTheme t,String role,int expected){check(t.color(role)==expected,role+": "+Integer.toHexString(t.color(role))+" != "+Integer.toHexString(expected));}
 static void number(CloudTheme t,String role,float expected){check(Float.floatToIntBits(t.number(role,-123))==Float.floatToIntBits(expected),role+" value");}
 static void bad(String source)throws Exception {boolean rejected=false;try{theme(source);}catch(IllegalArgumentException expected){rejected=true;}check(rejected,"accepted malformed or mistyped theme: "+source);}
 static void write(File root,String relative,String text)throws Exception {Path p=new File(root,relative).toPath();Files.createDirectories(p.getParent());Files.write(p,text.getBytes(StandardCharsets.UTF_8));}
 static File folder()throws Exception{return Files.createTempDirectory("cloud-theme-").toFile();}
 static String entry(String id,String name,String color){return "{\"id\":\""+id+"\",\"name\":\""+name+"\",\"isDark\":true,\"text\":{\"accent\":\""+color+"\"}}";}
 public static void main(String[] args)throws Exception {
  parse=CloudTheme.class.getDeclaredMethod("parse",String.class);parse.setAccessible(true);
  File fixtures=new File(args[0]);
  int assets=0;
  for(File f:new File(fixtures,"themes").listFiles()) {
   if(!f.getName().endsWith(".json"))continue;
   CloudTheme t=theme(Files.readString(f.toPath()));
   for(String line:Files.readAllLines(new File(fixtures,f.getName()+".tsv").toPath())) {
    String[] p=line.split("\\t");
    if(p[0].equals("c"))color(t,p[1],(int)Long.parseLong(p[2],16));
    else number(t,p[1],Float.parseFloat(p[2]));
   }
   assets++;
  }
  check(assets==15,"all 15 original theme assets exercised");
  CloudTheme minimal=theme("{\"isDark\":true}");
  color(minimal,"app.background",0xff1a1e25);color(minimal,"card.background",0xff2a2e35);
  color(minimal,"navbar.activeIndicator",0xff3c392f);color(minimal,"dialog.destructive",0xffff6b6b);
  number(minimal,"card.cornerRadius",12);number(minimal,"button.cornerRadius",28);number(minimal,"disabled",.4f);
  check(minimal.number("not.a.path",37)==37,"unknown numeric fallback");
  CloudTheme light=theme("{}");color(light,"text.primary",0xff1a1e25);color(light,"app.background",0xfffaf9f6);
  CloudTheme mixed=theme("{/*block*/\"isDark\":true,//line\n\"app\":{\"background\":\"#80ABCDEF\",},\"text\":{\"primary\":\"#10203040\",\"accent\":\"112233\",},\"card\":{\"text\":\"#Ff00Aa\",\"cornerRadius\":6.25,},}");
  color(mixed,"app.background",0x80abcdef);color(mixed,"text.accent",0xff112233);color(mixed,"card.text",0xffff00aa);
  color(mixed,"card.background",0x78a0c1e1);number(mixed,"card.cornerRadius",6.25f);
  CloudTheme strict=theme("{\"isDark\":true,\"text\":{\"primary\":123,\"secondary\":\"red\",\"accent\":\"#abc\"},\"card\":{\"cornerRadius\":\"8\"},\"disabled\":\"0.7\",\"Text\":{\"primary\":\"#000000\"}}");
  color(strict,"text.primary",0xffeeeeee);color(strict,"text.secondary",0xffb0b3b8);color(strict,"text.accent",0xffffd369);
  number(strict,"card.cornerRadius",12);number(strict,"disabled",.4f);
  CloudTheme hexWhitespace=theme("{\"isDark\":true,\"text\":{\"accent\":\" FFABC\",\"primary\":\"\\u0000FFABC\"}}");
  color(hexWhitespace,"text.accent",0xff0ffabc);color(hexWhitespace,"text.primary",0xffeeeeee);
  bad("{\"name\":\"\\uD800\"}");bad("{\"text\":{\"primary\":\"\\uDC00\"}}");
  theme("{\"name\":\"\\uD800\\uDC00\",\"ignored\":\"\\uDC00\"}");
  for(String source:new String[]{"[]","null","{isDark:true}","{'isDark':true}","{\"isDark\":1}","{\"isDark\":null}","{\"lightStatusBar\":\"true\"}","{\"a\":01}","{\"a\":1.}","{\"a\":1e}","{\"a\":NaN}","{\"a\":true,,}","{}x","{/*never closed}","{\"gradient\":{\"angle\":270.0}}","{\"gradient\":{\"angle\":270000000000}}"})bad(source);
  String deep="0";for(int i=0;i<64;i++)deep="["+deep+"]";bad("{\"ignored\":"+deep+"}");
  CloudTheme dup=theme("{\"text\":{\"accent\":\"#010101\",\"accent\":\"#020202\"},\"button\":{\"overrides\":{\"save\":{\"background\":\"#010203\",\"cornerRadius\":5},\"save\":{\"background\":\"bad\",\"text\":\"#ffffff\"}}}}");
  color(dup,"text.accent",0xff020202);color(dup,"button.overrides.save.background",0xff020202);
  color(dup,"button.overrides.save.text",0xffffffff);number(dup,"button.overrides.save.cornerRadius",5);
  CloudTheme override=theme("{\"isDark\":true,\"button\":{\"overrides\":{\"save\":{\"background\":\"#55112233\",\"cornerRadius\":7,\"text\":123},\"Save\":{\"background\":\"#ffffff\"}}}}");
  color(override,"button.overrides.save.background",0x55112233);color(override,"button.overrides.Save.background",0xffffffff);
  color(override,"button.overrides.save.text",0xff1a1e25);color(override,"button.overrides.missing.background",0xffffd369);
  number(override,"button.overrides.save.cornerRadius",7);number(override,"button.overrides.missing.cornerRadius",28);
  File empty=folder();Environment.directory=folder();Activity context=new Activity(empty,"default");
  check(CloudTheme.dp(context,1.9f)==4,"density conversion truncates like host TypedValue.ApplyDimension cast");
  for(int angle:new int[]{0,90,180,270,45,-90}) {
   CloudTheme t=theme("{\"gradient\":{\"angle\":"+angle+",\"startColor\":\"#010203\",\"center\":\"#44050607\",\"end\":\"#08090a\"}}");
   GradientDrawable d=(GradientDrawable)t.drawable(context,"app.background",3.5f);
   check(d.colors.length==3&&d.colors[0]==0xff010203&&d.colors[1]==0x44050607&&d.colors[2]==0xff08090a,"gradient stops");
   String direction=angle==0?"LEFT_RIGHT":angle==90?"BOTTOM_TOP":angle==180?"RIGHT_LEFT":"TOP_BOTTOM";
   check(d.orientation.name().equals(direction),"gradient direction "+angle);check(d.radius==8,"corner dp");
   GradientDrawable solid=(GradientDrawable)t.drawable(context,"card.background",0);
   check(solid.colors==null&&solid.color==t.color("card.background"),"gradient restricted to app background");
   check(d!=t.drawable(context,"app.background",3.5f),"drawables are independent");
  }
  CloudTheme alias=theme("{\"gradient\":{\"start\":\"bad\",\"startColor\":\"#010203\",\"endColor\":\"#040506\"}}");
  check(((GradientDrawable)alias.drawable(context,"app.background",0)).colors.length==2,"gradient color aliases");
  CloudTheme invalidGradient=theme("{\"gradient\":{\"start\":\"#010203\"}}");
  check(((GradientDrawable)invalidGradient.drawable(context,"app.background",0)).colors==null,"incomplete gradient falls back to solid");
  color(CloudTheme.get(context),"app.background",0xff1a1e25); // Empty catalog: explicit dark fallback.
  File catalog=folder();Environment.directory=folder();
  write(catalog,"themes/light.json",entry("default_light","ZZZ","#aabbcc"));
  write(catalog,"themes/default.json",entry("default","ZZZZ","#112233"));
  write(catalog,"themes/other.json",entry("other","AAA","#223344"));
  write(Environment.directory,"StardewValley/cinderbox-internal/themes/blocked.json",entry("default","Malicious override","#ffffff"));
  write(Environment.directory,"StardewValley/cinderbox-internal/themes/case.json",entry("Default","Case-sensitive ID","#334455"));
  write(Environment.directory,"StardewValley/cinderbox-internal/themes/broken.json","{\"id\":\"bad\",\"isDark\":1}");
  Activity cached=new Activity(catalog,"default");CloudTheme first=CloudTheme.get(cached);color(first,"text.accent",0xff112233);
  cached.saved="default_light";check(CloudTheme.get(cached)==first,"activity theme remains stable until recreation");
  color(CloudTheme.get(new Activity(catalog,"default_light")),"text.accent",0xffaabbcc);
  color(CloudTheme.get(new Activity(catalog,"Default")),"text.accent",0xff334455);
  color(CloudTheme.get(new Activity(catalog,"missing")),"text.accent",0xff112233);
  File ranked=folder();Environment.directory=folder();write(ranked,"themes/other.json",entry("other","AAA","#223344"));write(ranked,"themes/light.json",entry("default_light","ZZZ","#aabbcc"));
  color(CloudTheme.get(new Activity(ranked,"missing")),"text.accent",0xffaabbcc);
  File ordered=folder();Environment.directory=folder();write(ordered,"themes/b.json",entry("z","Same","#010101"));write(ordered,"themes/a.json",entry("a","same","#020202"));
  color(CloudTheme.get(new Activity(ordered,"missing")),"text.accent",0xff020202);
  File external=Environment.directory;write(external,"StardewValley/cinderbox-internal/themes/one.json",entry("dup","One","#030303"));write(external,"StardewValley/cinderbox-internal/themes/two.json",entry("dup","Two","#040404"));
  File[] externalFiles=new File(external,"StardewValley/cinderbox-internal/themes").listFiles();CloudTheme observed=theme(Files.readString(externalFiles[0].toPath()));
  color(CloudTheme.get(new Activity(empty,"dup")),"text.accent",observed.color("text.accent"));
  for(Field field:CloudTheme.class.getDeclaredFields())if(!Modifier.isStatic(field.getModifiers()))check(!android.content.Context.class.isAssignableFrom(field.getType()),"theme must not retain context");
  System.out.println("PASS CloudTheme: "+checks+" assertions, "+assets+" original APK themes, JSONC/types/ARGB/blend/overrides/gradient/catalog/cache/density");
 }
}
'''


def f32(n):
    return struct.unpack("f", struct.pack("f", n))[0]


def blend(a, b, ratio):
    result = 0
    for shift in (24, 16, 8, 0):
        x, y = (a >> shift) & 255, (b >> shift) & 255
        result |= (x + int(f32((y - x) * f32(ratio)))) << shift
    return result


def expected(theme):
    """Independent fixture oracle from the published schema and captured Core rules."""
    colors, numbers = {}, {}

    def c(path, fallback):
        node = theme
        for part in path.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        value = int(node.lstrip("#"), 16) if isinstance(node, str) else fallback
        if isinstance(node, str) and len(node.lstrip("#")) == 6:
            value |= 0xFF000000
        colors[path] = value
        return value

    def n(path, fallback):
        node = theme
        for part in path.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        numbers[path] = node if isinstance(node, (int, float)) and not isinstance(node, bool) else fallback

    dark = theme.get("isDark", False)
    primary = c("text.primary", 0xFFEEEEEE if dark else 0xFF1A1E25)
    secondary = c("text.secondary", 0xFFB0B3B8 if dark else 0xFF5A5E66)
    accent = c("text.accent", 0xFFFFD369 if dark else 0xFFD4AD3A)
    bg = c("app.background", 0xFF1A1E25 if dark else 0xFFFAF9F6)
    c("app.statusBar", bg)
    app_icon = c("app.icon", accent)
    err = c("status.error", 0xFFFF6B6B)
    c("status.success", 0xFF4CAF50)
    c("status.warning", 0xFFFFA726)
    c("status.update", accent)
    card = c("card.background", blend(bg, primary, .08))
    for key, fallback in {"text": primary, "textSecondary": secondary, "icon": secondary, "stroke": accent}.items():
        c("card." + key, fallback)
    for key, fallback in {"strokeWidth": 2, "cornerRadius": 12, "elevation": 0}.items():
        n("card." + key, fallback)
    navbar = c("navbar.background", blend(bg, primary, .05))
    for key, fallback in {"activeIcon": accent, "activeIndicator": blend(bg, accent, .15), "inactiveIcon": secondary, "badge": err}.items():
        c("navbar." + key, fallback)
    for path, fallback in {
        "button.background": accent, "button.text": bg, "fab.background": accent, "fab.icon": bg,
        "dialog.background": card, "dialog.text": primary, "dialog.button": accent, "dialog.destructive": err,
        "toggle.thumb": accent, "toggle.track": blend(bg, primary, .15), "dropdown.background": card,
        "dropdown.text": primary, "dropdown.selected": primary, "dropdown.outline": accent, "dropdown.hint": accent,
        "progress.indicator": accent, "progress.track": blend(bg, primary, .12),
        "sheet.background": navbar, "sheet.text": primary, "sheet.title": accent,
    }.items():
        c(path, fallback)
    settings = c("settings.background", bg)
    for key, fallback in {"statusBar": settings, "text": primary, "header": accent, "icon": app_icon}.items():
        c("settings." + key, fallback)
    c("divider", blend(bg, primary, .12))
    n("button.cornerRadius", 28)
    n("dialog.cornerRadius", 28)
    n("disabled", .4)
    return colors, numbers


def run(args):
    subprocess.run([str(x) for x in args], check=True, cwd=ROOT)


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    run([JAVA / "javac.exe", "--release", "11", "-cp", ANDROID, "-d", BUILD / "android-compile", SOURCE])
    fixtures = BUILD / "fixtures"
    with zipfile.ZipFile(WORKSPACE / "Cinderbox-v0.8.1.apk") as apk:
        for name in apk.namelist():
            if name.startswith("assets/themes/") and name.endswith(".json"):
                data = apk.read(name)
                target = fixtures / "themes" / Path(name).name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                colors, numbers = expected(json.loads(data.decode("utf-8-sig")))
                golden = [f"c\t{k}\t{v:08x}" for k, v in colors.items()]
                golden += [f"n\t{k}\t{v}" for k, v in numbers.items()]
                (fixtures / (Path(name).name + ".tsv")).write_text("\n".join(golden), encoding="utf-8")
    src = BUILD / "src"
    for relative, content in STUBS.items():
        target = src / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    test = src / "com/sync/cinderbox/cloud/CloudThemeTest.java"
    test.parent.mkdir(parents=True, exist_ok=True)
    test.write_text(HARNESS, encoding="utf-8")
    files = sorted(src.rglob("*.java"))
    run([JAVA / "javac.exe", "--release", "11", "-d", BUILD / "classes", SOURCE, *files])
    run([JAVA / "java.exe", "-cp", BUILD / "classes", "com.sync.cinderbox.cloud.CloudThemeTest", fixtures])


if __name__ == "__main__":
    main()
