"""Independent fake-AndroidX state-machine checks for production CloudNavigation.

This checks orchestration only, not rendering or the real Android lifecycle.
No shared harness or production source is rewritten.
"""
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT.parent / ".tools/jdk-17.0.21.1+2/bin"
BUILD = ROOT / "build/navigation-validation"
SOURCE = ROOT / "cloud-android/src/com/sync/cinderbox/cloud/CloudNavigation.java"

STUBS = {
    "android/os/Bundle.java": """package android.os;import java.util.*;
public class Bundle {Map<String,Object> map=new HashMap<>();
 public Bundle getBundle(String k){return (Bundle)map.get(k);}public void putBundle(String k,Bundle v){map.put(k,v);}
 public boolean getBoolean(String k){return Boolean.TRUE.equals(map.get(k));}public void putBoolean(String k,boolean v){map.put(k,v);}
 public int[] getIntArray(String k){return (int[])map.get(k);}public void putIntArray(String k,int[] v){map.put(k,v.clone());}
 public void putString(String k,String v){map.put(k,v);}public String getString(String k){return (String)map.get(k);}
 public <T> T getParcelable(String k){return (T)map.get(k);}public void putParcelable(String k,Object v){map.put(k,v);} }
""",
    "android/content/res/Resources.java": """package android.content.res;
public class Resources {public static class Metrics{public float density=2;}public Metrics getDisplayMetrics(){return new Metrics();}}
""",
    "android/content/res/ColorStateList.java": """package android.content.res;
public class ColorStateList {int c;public static ColorStateList valueOf(int c){ColorStateList v=new ColorStateList();v.c=c;return v;}public boolean isStateful(){return false;}public int getDefaultColor(){return c;}public int getColorForState(int[] s,int fallback){return c;}}
""",
    "android/app/Activity.java": """package android.app;import android.view.*;import java.util.*;
public class Activity {public Map<Integer,View> views=new HashMap<>();public Window window=new Window();public boolean destroyed;
 public Window getWindow(){return window;}public View findViewById(int id){return views.get(id);}public boolean isDestroyed(){return destroyed;}
 public android.content.res.Resources getResources(){return new android.content.res.Resources();}}
""",
    "android/view/Window.java": """package android.view;public class Window {final View decor=new View();public View getDecorView(){return decor;}}""",
    "android/view/ViewTreeObserver.java": """package android.view;import java.util.*;
public class ViewTreeObserver {public List<Runnable> listeners=new ArrayList<>();public void addOnGlobalLayoutListener(Runnable r){listeners.add(r);}public void dispatch(){for(Runnable r:new ArrayList<>(listeners))r.run();}}
""",
    "android/view/View.java": """package android.view;import java.util.*;
public class View {public static final int VISIBLE=0,INVISIBLE=4,GONE=8;int visibility=0;final ViewTreeObserver observer=new ViewTreeObserver();List<Runnable> posts=new ArrayList<>();
 public int getVisibility(){return visibility;}public void setVisibility(int v){visibility=v;}public ViewTreeObserver getViewTreeObserver(){return observer;}
 public boolean post(Runnable r){posts.add(r);return true;}public void flush(){while(!posts.isEmpty()){List<Runnable> p=new ArrayList<>(posts);posts.clear();for(Runnable r:p)r.run();}}}
""",
    "android/view/MenuItem.java": """package android.view;public class MenuItem {final int id;public boolean checked;Menu owner;public MenuItem(int id){this.id=id;}public int getItemId(){return id;}public MenuItem setIcon(android.graphics.drawable.Drawable d){return this;}public MenuItem setCheckable(boolean b){return this;}public MenuItem setChecked(boolean b){checked=b;if(b&&owner!=null)owner.checked.accept(id);return this;}}
""",
    "android/view/Menu.java": """package android.view;import java.util.*;
public class Menu {public static final int NONE=0;public Map<Integer,MenuItem> items=new LinkedHashMap<>();public java.util.function.IntConsumer checked=(id)->{};public MenuItem findItem(int id){return items.get(id);}public MenuItem add(int group,int id,int order,String text){MenuItem i=new MenuItem(id);i.owner=this;items.put(id,i);return i;}}
""",
    "android/widget/Toast.java": """package android.widget;public class Toast {public static final int LENGTH_LONG=1,LENGTH_SHORT=0;public static String last;public static Toast makeText(android.app.Activity a,String text,int length){last=text;return new Toast();}public void show(){}}
""",
    "android/graphics/Paint.java": """package android.graphics;public class Paint {public static final int ANTI_ALIAS_FLAG=1;public Paint(int f){}public void setColor(int c){}public void setAlpha(int a){}public void setColorFilter(ColorFilter f){}}""",
    "android/graphics/Path.java": """package android.graphics;public class Path {public void moveTo(float a,float b){}public void cubicTo(float a,float b,float c,float d,float e,float f){}public void lineTo(float a,float b){}public void close(){}}""",
    "android/graphics/Rect.java": """package android.graphics;public class Rect {public int left,top;public int width(){return 24;}public int height(){return 24;}}""",
    "android/graphics/Canvas.java": """package android.graphics;public class Canvas {public int save(){return 0;}public void translate(float a,float b){}public void scale(float a,float b){}public void drawPath(Path p,Paint paint){}public void restoreToCount(int n){}}""",
    "android/graphics/ColorFilter.java": """package android.graphics;public class ColorFilter {}""",
    "android/graphics/PixelFormat.java": """package android.graphics;public class PixelFormat {public static final int TRANSLUCENT=-3;}""",
    "android/graphics/drawable/Drawable.java": """package android.graphics.drawable;public abstract class Drawable {public android.graphics.Rect getBounds(){return new android.graphics.Rect();}public int[] getState(){return new int[0];}public void invalidateSelf(){} }""",
    "androidx/lifecycle/Lifecycle.java": """package androidx.lifecycle;public class Lifecycle {public enum State{CREATED,RESUMED}}""",
    "androidx/fragment/app/Fragment.java": """package androidx.fragment.app;import android.os.Bundle;import androidx.lifecycle.Lifecycle;
public class Fragment {public int id;public String tag;public boolean added,hidden;public Lifecycle.State max=Lifecycle.State.RESUMED;public Bundle args;public SavedState initial;
 public static class SavedState {public String screen;public SavedState(String s){screen=s;}}
 public boolean isAdded(){return added;}public int getId(){return id;}public void setArguments(Bundle b){args=b;}public void setInitialSavedState(SavedState s){initial=s;}public SavedState capture(){return new SavedState("default");}}
""",
    "androidx/fragment/app/FragmentActivity.java": """package androidx.fragment.app;
public class FragmentActivity extends android.app.Activity {public FragmentManager fm=new FragmentManager();public FragmentManager getSupportFragmentManager(){return fm;}}
""",
    "androidx/fragment/app/FragmentManager.java": """package androidx.fragment.app;import java.util.*;
public class FragmentManager {public List<Fragment> fragments=new ArrayList<>();public boolean saved,failNext;public Runnable pending;
 public boolean isStateSaved(){return saved;}public boolean executePendingTransactions(){if(pending!=null){Runnable r=pending;pending=null;r.run();return true;}return false;}
 public Fragment findFragmentById(int id){for(int i=fragments.size()-1;i>=0;i--){Fragment f=fragments.get(i);if(f.added&&f.id==id)return f;}return null;}
 public Fragment findFragmentByTag(String tag){for(Fragment f:fragments)if(f.added&&tag.equals(f.tag))return f;return null;}
 public List<Fragment> getFragments(){return new ArrayList<>(fragments);}public FragmentTransaction beginTransaction(){return new FragmentTransaction(this);}
 public Fragment.SavedState saveFragmentInstanceState(Fragment f){if(!f.added)throw new IllegalStateException("not added");return f.capture();}
 public void seed(Fragment f,int id,String tag){f.id=id;f.tag=tag;f.added=true;fragments.add(f);} }
""",
    "androidx/fragment/app/FragmentTransaction.java": """package androidx.fragment.app;import java.util.*;import androidx.lifecycle.Lifecycle;
public class FragmentTransaction {FragmentManager fm;List<Runnable> actions=new ArrayList<>();FragmentTransaction(FragmentManager f){fm=f;}
 public FragmentTransaction hide(Fragment f){actions.add(()->f.hidden=true);return this;}public FragmentTransaction show(Fragment f){actions.add(()->f.hidden=false);return this;}
 public FragmentTransaction setMaxLifecycle(Fragment f,Lifecycle.State state){actions.add(()->f.max=state);return this;}
 public FragmentTransaction add(int id,Fragment f,String tag){actions.add(()->fm.seed(f,id,tag));return this;}
 public FragmentTransaction remove(Fragment f){actions.add(()->{f.added=false;fm.fragments.remove(f);});return this;}
 public void commitNow(){if(fm.failNext){fm.failNext=false;throw new IllegalStateException("injected failure");}for(Runnable r:actions)r.run();}}
""",
    "com/google/android/material/navigation/NavigationBarView.java": """package com.google.android.material.navigation;
public class NavigationBarView extends android.view.View {public static final int LABEL_VISIBILITY_LABELED=1;}
""",
    "com/google/android/material/bottomnavigation/BottomNavigationView.java": """package com.google.android.material.bottomnavigation;import android.view.*;import java.util.function.IntPredicate;import com.sync.cinderbox.cloud.CloudNavigation;
public class BottomNavigationView extends com.google.android.material.navigation.NavigationBarView {public Menu menu=new Menu();public int selected;public IntPredicate nativeListener=(id)->false;
 public BottomNavigationView(){menu.checked=(id)->{selected=id;for(MenuItem i:menu.items.values())i.checked=i.getItemId()==id;};}
 public Menu getMenu(){return menu;}public void setLabelVisibilityMode(int mode){}
 public void setSelectedItemId(int id){MenuItem item=menu.findItem(id);if(item==null)return;boolean accept=CloudNavigation.intercept(item);if(!accept)accept=nativeListener.test(id);if(accept)item.setChecked(true);}}
""",
    "com/sync/cinderbox/cloud/CloudTheme.java": """package com.sync.cinderbox.cloud;public class CloudTheme {public static CloudTheme get(android.app.Activity a){return new CloudTheme();}}""",
    "com/sync/cinderbox/cloud/CloudPaths.java": """package com.sync.cinderbox.cloud;class CloudPaths {static String active(android.app.Activity a){return "desktop";}}""",
    "com/sync/cinderbox/cloud/CloudFragment.java": """package com.sync.cinderbox.cloud;import androidx.fragment.app.Fragment;
public class CloudFragment extends Fragment {public String screen="list";public boolean consumeBack;public int backCalls;public boolean handleBack(){backCalls++;return consumeBack;}
 public void setInitialSavedState(SavedState s){super.setInitialSavedState(s);screen=s.screen;}public SavedState capture(){return new SavedState(screen);}}
""",
}

HARNESS = r'''package com.sync.cinderbox.cloud;
import android.os.Bundle;import android.view.*;import androidx.fragment.app.*;import androidx.lifecycle.Lifecycle;
import com.google.android.material.bottomnavigation.BottomNavigationView;

public class CloudNavigationTest {
 static final int MODS=0x7f080191,BAR=0x7f08005e;
 static int checks;
 static void check(boolean b,String reason){checks++;if(!b)throw new AssertionError(reason);}
 static class Fixture {
  final FragmentActivity a=new FragmentActivity();final BottomNavigationView nav=new BottomNavigationView();
  final Fragment home=new Fragment(),mods=new Fragment();int nativeCalls,sameNoops;
  Fixture(){a.views.put(CloudNavigation.NAV,nav);a.views.put(BAR,new View());a.views.put(CloudNavigation.CHROME[0],new View());View fab=new View();fab.setVisibility(View.INVISIBLE);a.views.put(CloudNavigation.CHROME[1],fab);
   nav.menu.add(0,CloudNavigation.HOME,0,"home");nav.menu.add(0,MODS,1,"mods");nav.selected=CloudNavigation.HOME;
   a.fm.seed(home,CloudNavigation.CONTENT,"home");
   nav.nativeListener=(id)->{nativeCalls++;Fragment target=id==CloudNavigation.HOME?home:id==MODS?mods:null;if(target==null)return false;
    if(a.fm.findFragmentById(CloudNavigation.CONTENT)==target){sameNoops++;return true;}
    for(Fragment f:a.fm.fragments)f.added=false;a.fm.fragments.clear();a.fm.seed(target,CloudNavigation.CONTENT,id==CloudNavigation.HOME?"home":"mods");return true;};
  }
  void install(Bundle b){CloudNavigation.install(a,b);a.getWindow().getDecorView().flush();nav.flush();}
  CloudFragment cloud(){Fragment f=a.fm.findFragmentByTag(CloudNavigation.TAG);return f instanceof CloudFragment?(CloudFragment)f:null;}
  void open(){CloudNavigation.open(a);nav.flush();a.getWindow().getDecorView().flush();}
  void chrome(int first,int second){check(a.findViewById(CloudNavigation.CHROME[0]).getVisibility()==first,"play visibility");check(a.findViewById(CloudNavigation.CHROME[1]).getVisibility()==second,"FAB visibility");}
 }
 public static void main(String[] args)throws Exception {
  Fixture f=new Fixture();f.install(null);check(f.nav.menu.items.size()==3,"fourth item added to existing test menu");
  f.a.getWindow().getDecorView().getViewTreeObserver().dispatch();check(f.nav.menu.items.size()==3,"attach idempotent");f.open();
  CloudFragment first=f.cloud();check(first!=null&&first.added,"cloud added");check(f.home.added&&f.home.hidden,"managed page retained and hidden");check(f.home.max==Lifecycle.State.CREATED,"hidden managed lifecycle reduced");f.chrome(View.GONE,View.GONE);
  // Host/config callbacks may re-show chrome after the cloud transaction completed.
  f.a.findViewById(CloudNavigation.CHROME[0]).setVisibility(View.VISIBLE);f.a.findViewById(CloudNavigation.CHROME[1]).setVisibility(View.VISIBLE);
  f.a.getWindow().getDecorView().getViewTreeObserver().dispatch();f.chrome(View.GONE,View.GONE);
  f.a.getWindow().getDecorView().getViewTreeObserver().dispatch();f.chrome(View.GONE,View.GONE);
  f.a.views.put(CloudNavigation.CHROME[0],new View());f.a.findViewById(BAR).setVisibility(View.GONE);
  f.a.getWindow().getDecorView().getViewTreeObserver().dispatch();f.chrome(View.GONE,View.GONE);f.a.findViewById(BAR).setVisibility(View.VISIBLE);
  f.a.findViewById(CloudNavigation.CHROME[0]).setVisibility(View.VISIBLE);f.a.findViewById(CloudNavigation.CHROME[1]).setVisibility(View.VISIBLE);
  f.nav.setSelectedItemId(CloudNavigation.CLOUD);f.chrome(View.GONE,View.GONE);check(f.cloud()==first,"cloud reselect keeps original fragment");
  first.screen="detail";f.nav.setSelectedItemId(CloudNavigation.HOME);check(f.sameNoops==1,"restore managed page before same-tab native no-op");
  check(f.cloud()==null&&f.home.added&&!f.home.hidden&&f.home.max==Lifecycle.State.RESUMED,"managed page resumed");f.chrome(View.VISIBLE,View.INVISIBLE);
  f.open();check(f.cloud()!=first,"new cloud fragment after remove");check("detail".equals(f.cloud().screen),"page saved-state restored on revisit");
  f.nav.setSelectedItemId(MODS);check(f.a.fm.findFragmentById(CloudNavigation.CONTENT)==f.mods,"native different-tab route preserved");f.chrome(View.VISIBLE,View.INVISIBLE);
  f.open();CloudFragment back=f.cloud();back.consumeBack=true;check(CloudNavigation.back(),"detail back consumed");check(f.cloud()==back&&back.backCalls==1,"detail handler before tab back");
  back.consumeBack=false;check(CloudNavigation.back(),"tab back consumed");check(f.nav.selected==CloudNavigation.HOME&&f.cloud()==null,"back returns home through native route");
  check(!CloudNavigation.back(),"native back preserved outside cloud");
  f.open();f.cloud().screen="versions";Bundle state=new Bundle();CloudNavigation.save(f.a,state);check(state.getBundle(CloudNavigation.KEY).getBoolean("selected"),"selected state saved");
  Fixture recreated=new Fixture();recreated.home.hidden=true;recreated.home.max=Lifecycle.State.CREATED;CloudFragment restored=new CloudFragment();restored.screen="versions";recreated.a.fm.seed(restored,CloudNavigation.CONTENT,CloudNavigation.TAG);recreated.a.findViewById(CloudNavigation.CHROME[0]).setVisibility(View.GONE);recreated.a.findViewById(CloudNavigation.CHROME[1]).setVisibility(View.GONE);
  recreated.install(state);check(recreated.cloud()==restored,"reuse auto-restored cloud");check(recreated.a.fm.fragments.size()==2,"restore does not duplicate cloud");check(recreated.nav.selected==CloudNavigation.CLOUD,"cloud menu restored");
  recreated.a.findViewById(CloudNavigation.CHROME[0]).setVisibility(View.VISIBLE);recreated.a.findViewById(CloudNavigation.CHROME[1]).setVisibility(View.VISIBLE);
  recreated.a.getWindow().getDecorView().getViewTreeObserver().dispatch();recreated.chrome(View.GONE,View.GONE);
  recreated.nav.setSelectedItemId(CloudNavigation.HOME);check(recreated.cloud()==null&&!recreated.home.hidden,"restored cloud can leave to managed page");recreated.chrome(View.VISIBLE,View.INVISIBLE);
  recreated.a.getWindow().getDecorView().getViewTreeObserver().dispatch();recreated.chrome(View.VISIBLE,View.INVISIBLE);
  recreated.open();check("versions".equals(recreated.cloud().screen),"restored detail persists after leave/reopen");
  Fixture nativeReplaced=new Fixture();CloudFragment oldCloud=new CloudFragment();nativeReplaced.home.hidden=true;nativeReplaced.a.fm.seed(oldCloud,CloudNavigation.CONTENT,CloudNavigation.TAG);
  nativeReplaced.a.fm.pending=()->{oldCloud.added=false;nativeReplaced.a.fm.fragments.remove(oldCloud);nativeReplaced.home.hidden=false;nativeReplaced.home.max=Lifecycle.State.RESUMED;};
  nativeReplaced.install(state);check(nativeReplaced.cloud()!=oldCloud&&"versions".equals(nativeReplaced.cloud().screen),"pending managed restore replacement respected, saved cloud detail recovered");
  nativeReplaced.nav.setSelectedItemId(CloudNavigation.HOME);Bundle notSelected=new Bundle();CloudNavigation.save(nativeReplaced.a,notSelected);
  Fixture hiddenState=new Fixture();hiddenState.install(notSelected);check(hiddenState.cloud()==null,"unselected cloud not auto-opened");hiddenState.open();check("versions".equals(hiddenState.cloud().screen),"unselected page state survives activity recreation");
  Fixture failed=new Fixture();failed.install(null);failed.a.fm.failNext=true;failed.open();check(failed.cloud()==null&&!failed.home.hidden,"failed transaction leaves managed page");failed.chrome(View.VISIBLE,View.INVISIBLE);check(failed.nav.selected==CloudNavigation.HOME,"failed show keeps menu on original page");failed.open();check(failed.cloud()!=null,"failed show clears preparing gate");
  Fixture notReady=new Fixture();notReady.a.fm.fragments.clear();notReady.install(null);notReady.open();check(notReady.cloud()==null,"missing managed page safely rejects cloud");notReady.chrome(View.VISIBLE,View.INVISIBLE);
  Fixture saved=new Fixture();saved.install(null);saved.a.fm.saved=true;saved.open();check(saved.cloud()==null,"saved FragmentManager rejects new show");saved.chrome(View.VISIBLE,View.INVISIBLE);saved.a.fm.saved=false;saved.open();saved.a.fm.saved=true;saved.nav.setSelectedItemId(CloudNavigation.HOME);saved.nav.flush();check(saved.cloud()!=null,"saved manager retains visible cloud");check(saved.nav.selected==CloudNavigation.CLOUD,"rejected leave retains cloud menu selection");
  saved.a.findViewById(CloudNavigation.CHROME[0]).setVisibility(View.VISIBLE);saved.a.findViewById(CloudNavigation.CHROME[1]).setVisibility(View.VISIBLE);
  saved.a.getWindow().getDecorView().getViewTreeObserver().dispatch();saved.chrome(View.GONE,View.GONE);
  Fixture late=new Fixture();late.a.views.remove(CloudNavigation.CHROME[1]);late.install(null);late.open();
  View lateFab=new View();late.a.views.put(CloudNavigation.CHROME[1],lateFab);late.a.getWindow().getDecorView().getViewTreeObserver().dispatch();late.chrome(View.GONE,View.GONE);
  late.nav.setSelectedItemId(CloudNavigation.HOME);late.chrome(View.VISIBLE,View.GONE);
  CloudNavigation.destroy(saved.a);CloudNavigation.destroy(late.a);check(!CloudNavigation.back(),"destroy removes navigation state");
  android.view.MenuItem foreign=new android.view.MenuItem(CloudNavigation.CLOUD);check(!CloudNavigation.intercept(foreign),"foreign menu implementors passed through");
  System.out.println("PASS CloudNavigation: "+checks+" assertions, fake-AndroidX same/different tab, back, config restore, saved-state, failures/chrome/reassert/late views, destroy");
 }
}
'''


def main():
    src = BUILD / "src"
    for name, content in STUBS.items():
        target = src / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    target = src / "com/sync/cinderbox/cloud/CloudNavigationTest.java"
    target.write_text(HARNESS, encoding="utf-8")
    subprocess.run([str(JAVA / "javac.exe"), "--release", "11", "-encoding", "UTF-8", "-d", str(BUILD / "classes"), str(SOURCE), *map(str, sorted(src.rglob("*.java")))], check=True, cwd=ROOT)
    subprocess.run([str(JAVA / "java.exe"), "-cp", str(BUILD / "classes"), "com.sync.cinderbox.cloud.CloudNavigationTest"], check=True, cwd=ROOT)


if __name__ == "__main__":
    main()
