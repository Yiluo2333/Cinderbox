package com.sync.cinderbox.cloud;

import android.app.Activity;
import android.content.res.ColorStateList;
import android.os.Bundle;
import android.graphics.*;
import android.graphics.drawable.Drawable;
import android.view.*;
import android.widget.Toast;
import androidx.fragment.app.*;
import androidx.lifecycle.Lifecycle;
import com.google.android.material.bottomnavigation.BottomNavigationView;
import com.google.android.material.navigation.NavigationBarView;
import java.lang.ref.WeakReference;
import java.util.*;

/** An actual fourth host Fragment. Existing three managed destinations stay authoritative. */
public final class CloudNavigation {
    static final int CLOUD=0x00cb0004, HOME=0x7f080190, NAV=0x7f08005f, CONTENT=0x7f08008a;
    static final int[] CHROME={0x7f0801ec,0x7f0800ce};
    static final String TAG="cinderbox-cloud-tab",KEY="cinderbox.cloud.navigation.v1";
    private static final Map<Activity,State> states=new WeakHashMap<>();
    private static WeakReference<Activity> recent=new WeakReference<>(null);
    static final class State {
        final WeakReference<FragmentActivity> host; BottomNavigationView nav;
        Fragment previous; CloudFragment cloud; boolean selected,restored,preparing;
        Bundle restore; Fragment.SavedState pageState; final int[] visibility=new int[CHROME.length];
        State(FragmentActivity a,Bundle b){host=new WeakReference<>(a);restore=b==null?null:b.getBundle(KEY);if(restore!=null){pageState=restore.getParcelable("fragment");int[] v=restore.getIntArray("chrome");if(v!=null&&v.length==visibility.length)System.arraycopy(v,0,visibility,0,v.length);}}
    }
    public static void install(Activity activity,Bundle saved){
        if(!(activity instanceof FragmentActivity)||states.containsKey(activity))return;
        State s=new State((FragmentActivity)activity,saved);states.put(activity,s);recent=new WeakReference<>(activity);
        View decor=activity.getWindow().getDecorView();
        decor.getViewTreeObserver().addOnGlobalLayoutListener(()->attach(s));attach(s);
    }
    static void attach(State s){
        FragmentActivity a=s.host.get();if(a==null||a.isDestroyed()||s.preparing)return;
        // Host configuration/layout callbacks may re-show launch controls after show().
        if(s.selected)hideChrome(a);
        View view=a.findViewById(NAV),bar=a.findViewById(0x7f08005e);
        if(!(view instanceof BottomNavigationView)||bar==null||bar.getVisibility()!=View.VISIBLE)return;
        s.nav=(BottomNavigationView)view;
        CloudTheme.get(a); // Match the host: resolve external theme files once per Activity.
        if(s.nav.getMenu().findItem(CLOUD)==null){
            s.nav.getMenu().add(Menu.NONE,CLOUD,3,"存档").setIcon(new CloudIcon(a)).setCheckable(true);
            s.nav.setLabelVisibilityMode(NavigationBarView.LABEL_VISIBILITY_LABELED);
        }
        if(!s.restored){s.restored=true;
            if(s.restore!=null&&s.restore.getBoolean("selected"))a.getWindow().getDecorView().post(()->open(a));
        }
    }
    public static boolean intercept(MenuItem item){
        for(State s:new ArrayList<>(states.values())){
            if(s.nav==null||s.nav.getMenu().findItem(item.getItemId())!=item)continue;
            FragmentActivity a=s.host.get();if(a==null)return false;recent=new WeakReference<>(a);
            if(item.getItemId()==CLOUD)return show(s);
            if(s.selected){
                // The managed navigator still names the prior page. Restore it even when
                // selecting that same managed destination would otherwise be a no-op.
                if(!leave(s)){s.nav.post(()->{MenuItem cloud=s.nav.getMenu().findItem(CLOUD);if(s.selected&&cloud!=null)cloud.setChecked(true);});return true;}
            }
            return false;
        }
        return false;
    }
    public static void open(Activity a){
        State s=states.get(a);if(s==null){install(a,null);s=states.get(a);}if(s==null)return;
        attach(s);if(s.nav==null){Toast.makeText(a,"请先完成启动器初始化，再打开存档",Toast.LENGTH_LONG).show();return;}
        if(show(s))s.nav.setSelectedItemId(CLOUD);
    }
    static Fragment managedPage(FragmentManager fm){
        Fragment current=fm.findFragmentById(CONTENT);
        if(current!=null&&!(current instanceof CloudFragment))return current;
        List<Fragment> all=fm.getFragments();
        for(int i=all.size()-1;i>=0;i--){Fragment f=all.get(i);if(f.isAdded()&&f.getId()==CONTENT&&!(f instanceof CloudFragment))return f;}
        return null;
    }
    static boolean show(State s){
        FragmentActivity a=s.host.get();if(a==null||s.preparing)return false;if(s.selected){hideChrome(a);return true;}
        FragmentManager fm=a.getSupportFragmentManager();if(fm.isStateSaved())return false;
        s.preparing=true;boolean chromeHidden=false;
        try{
            fm.executePendingTransactions();s.previous=managedPage(fm);
            if(s.previous==null)throw new IllegalStateException("launcher page not ready");
            Fragment existing=fm.findFragmentByTag(TAG);
            s.cloud=existing instanceof CloudFragment?(CloudFragment)existing:null;
            boolean restoredCloud=s.cloud!=null&&s.cloud.isAdded();
            if(s.cloud==null){s.cloud=new CloudFragment();Bundle args=new Bundle();args.putString("platform",CloudPaths.active(a));s.cloud.setArguments(args);
                if(s.pageState!=null)s.cloud.setInitialSavedState(s.pageState);}
            for(int i=0;i<CHROME.length;i++){View v=a.findViewById(CHROME[i]);
                if(!restoredCloud)s.visibility[i]=v==null?View.GONE:v.getVisibility();if(v!=null)v.setVisibility(View.GONE);}
            chromeHidden=true;
            FragmentTransaction tx=fm.beginTransaction().hide(s.previous).setMaxLifecycle(s.previous,Lifecycle.State.CREATED);
            if(restoredCloud)tx.show(s.cloud).setMaxLifecycle(s.cloud,Lifecycle.State.RESUMED);
            else tx.add(CONTENT,s.cloud,TAG);
            tx.commitNow();s.selected=true;
            a.findViewById(0x7f08005e).setVisibility(View.VISIBLE);return true;
        }catch(RuntimeException e){
            if(chromeHidden)restoreChrome(s,a);
            Toast.makeText(a,"存档页面暂时无法打开："+e.getClass().getSimpleName(),Toast.LENGTH_LONG).show();return false;
        }finally{s.preparing=false;}
    }
    static void restoreChrome(State s,Activity a){
        for(int i=0;i<CHROME.length;i++){View v=a.findViewById(CHROME[i]);if(v!=null)v.setVisibility(s.visibility[i]);}
    }
    static void hideChrome(Activity a){
        for(int id:CHROME){View v=a.findViewById(id);if(v!=null&&v.getVisibility()!=View.GONE)v.setVisibility(View.GONE);}
    }
    static boolean leave(State s){
        FragmentActivity a=s.host.get();if(a==null)return false;FragmentManager fm=a.getSupportFragmentManager();if(fm.isStateSaved())return false;
        if(s.previous==null||!s.previous.isAdded())s.previous=managedPage(fm);
        if(s.previous==null){Toast.makeText(a,"启动器页面正在恢复，请稍后重试",Toast.LENGTH_SHORT).show();return false;}
        FragmentTransaction tx=fm.beginTransaction();
        if(s.cloud!=null&&s.cloud.isAdded()){s.pageState=fm.saveFragmentInstanceState(s.cloud);tx.remove(s.cloud);}
        tx.show(s.previous).setMaxLifecycle(s.previous,Lifecycle.State.RESUMED).commitNow();
        s.cloud=null;s.previous=null;s.selected=false;restoreChrome(s,a);return true;
    }
    public static boolean back(){
        Activity a=recent.get();State s=a==null?null:states.get(a);if(s==null||!s.selected)return false;
        if(s.cloud!=null&&s.cloud.handleBack())return true;
        s.nav.setSelectedItemId(HOME);return true;
    }
    public static void save(Activity a,Bundle out){
        State s=states.get(a);if(s==null)return;Bundle b=new Bundle();b.putBoolean("selected",s.selected);b.putIntArray("chrome",s.visibility);
        FragmentActivity host=s.host.get();if(host!=null&&s.cloud!=null&&s.cloud.isAdded()){
            Fragment.SavedState state=host.getSupportFragmentManager().saveFragmentInstanceState(s.cloud);b.putParcelable("fragment",state);
        }else if(s.pageState!=null)b.putParcelable("fragment",s.pageState);out.putBundle(KEY,b);
    }
    public static void destroy(Activity a){states.remove(a);if(recent.get()==a)recent.clear();}
    static final class CloudIcon extends Drawable {
        final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);final Path path=new Path();final int size;ColorStateList tint;
        CloudIcon(Activity a){size=(int)(24*a.getResources().getDisplayMetrics().density+.5f);p.setColor(0xffb0b3b8);
            path.moveTo(19.35f,10.04f);path.cubicTo(18.67f,6.59f,15.64f,4,12,4);path.cubicTo(9.11f,4,6.6f,5.64f,5.35f,8.04f);path.cubicTo(2.34f,8.36f,0,10.91f,0,14);path.cubicTo(0,17.31f,2.69f,20,6,20);path.lineTo(19,20);path.cubicTo(21.76f,20,24,17.76f,24,15);path.cubicTo(24,12.36f,21.95f,10.22f,19.35f,10.04f);path.close();}
        public void draw(Canvas c){Rect b=getBounds();int n=c.save();c.translate(b.left,b.top);c.scale(b.width()/24f,b.height()/24f);c.drawPath(path,p);c.restoreToCount(n);}
        public void setAlpha(int alpha){p.setAlpha(alpha);invalidateSelf();}public void setColorFilter(ColorFilter f){p.setColorFilter(f);invalidateSelf();}
        public void setTintList(ColorStateList colors){tint=colors;onStateChange(getState());}public void setTint(int color){setTintList(ColorStateList.valueOf(color));}
        public boolean isStateful(){return tint!=null&&tint.isStateful();}protected boolean onStateChange(int[] state){if(tint==null)return false;p.setColor(tint.getColorForState(state,tint.getDefaultColor()));invalidateSelf();return true;}
        public int getOpacity(){return PixelFormat.TRANSLUCENT;}public int getIntrinsicWidth(){return size;}public int getIntrinsicHeight(){return size;}
    }
}
