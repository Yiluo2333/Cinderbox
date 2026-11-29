package com.sync.cinderbox.cloud;

import android.app.AlertDialog;
import android.content.*;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.os.*;
import android.text.InputType;
import android.view.*;
import android.widget.*;
import androidx.fragment.app.Fragment;
import com.google.zxing.BarcodeFormat;
import com.google.zxing.common.BitMatrix;
import com.google.zxing.qrcode.QRCodeWriter;
import java.text.DateFormat;
import java.util.*;
import java.util.concurrent.atomic.AtomicLong;

/** Launcher destination; networking and account storage remain in the cloud process. */
public final class CloudFragment extends Fragment {
    private static final String LIST="list",FARM="farm",LOGIN="login",MORE="more",ADVANCED="advanced",DIAGNOSTICS="diagnostics",BACKUPS="backups",VIEWER="viewer";
    private static final String LOGIN_CHOOSE="choose",LOGIN_QR="qr",LOGIN_APPROVE="approve",LOGIN_GUARD="guard";
    private static final AtomicLong IDS=new AtomicLong(System.currentTimeMillis());
    private String screen=LIST,platform="desktop",selectedFarm="",loginMethod=LOGIN_CHOOSE;
    private String account="unbound",steamId="",boundAccount="unbound",accountName="";
    private String viewerSource="local",viewerTab="farmer",viewerTitle="",viewerMessage="";
    private String note="正在连接云进程…",queue="",scheduler="尚未确认",guardKind="",guardDetail="",lastResult="",listMessage="正在读取标准存档…",loginDiagnostics="";
    private boolean authenticated,busy,cloudKnown,listLoaded,listLoading,started,boundRequested,connected,qrWanted,viewerLoading,localAccountDesktopConfirmed,localAccountMobileConfirmed,notificationRequestPending;
    private int lifecycleToken;
    private long lastListAt;
    private final LinkedHashMap<String,Farm> farms=new LinkedHashMap<>();
    private final ArrayList<String> backups=new ArrayList<>();
    private final ArrayList<Bundle> viewerSections=new ArrayList<>();
    private final HashMap<String,Integer> positions=new HashMap<>();
    private final HashMap<Long,Pending> pending=new HashMap<>();
    private final HashMap<String,Long> latest=new HashMap<>();
    private final ArrayList<Button> guarded=new ArrayList<>();
    private final ArrayList<AlertDialog> dialogs=new ArrayList<>();
    private Messenger service,reply;
    private Context bindingContext;
    private CloudTheme theme;
    private FrameLayout frame;
    private ScrollView scroll;
    private LinearLayout page,farmList,guardCard,guardCodeControls,notificationCard;
    private TextView statusText,accountTitle,accountDetails,queueText,scheduleText,listSummary,loginStatus,guardStatus,guardTitle,notificationStatus,loginDiagnosticsText;
    private Button accountAction,refreshButton,guardCodeSwitch,guardApprove,notificationAction;
    private EditText username,password,guard;
    private ImageView qrImage;
    private Bitmap qrBitmap;
    private final ViewTreeObserver.OnGlobalLayoutListener hostLayout=this::applyHostInsets;

    public CloudFragment() {}
    public static CloudFragment newInstance(String platform){CloudFragment f=new CloudFragment();Bundle b=new Bundle();b.putString("platform",platform);f.setArguments(b);return f;}

    @Override public void onCreate(Bundle state){
        super.onCreate(state);String p=getArguments()==null?null:getArguments().getString("platform");
        if(p==null&&getContext()!=null)p=CloudPaths.active(getContext());platform=normalize(p);
        if(state!=null){platform=normalize(state.getString("platform",platform));String s=state.getString("screen",LIST);screen=validScreen(s)?s:LIST;selectedFarm=state.getString("farm","");String method=state.getString("loginMethod",LOGIN_CHOOSE);loginMethod=validLoginMethod(method)?method:LOGIN_CHOOSE;
            viewerSource="cloud".equals(state.getString("viewerSource"))?"cloud":"local";String tab=state.getString("viewerTab","farmer");viewerTab=validViewerTab(tab)?tab:"farmer";
            Bundle saved=state.getBundle("scroll");if(saved!=null)for(String key:saved.keySet())positions.put(key,saved.getInt(key));}
    }
    @Override public View onCreateView(LayoutInflater inflater,ViewGroup container,Bundle state){
        theme=CloudTheme.get(requireActivity());frame=new FrameLayout(requireContext());frame.setBackground(uiDrawable("app.background",0));
        frame.setOnApplyWindowInsetsListener((view,insets)->{view.post(this::applyHostInsets);return insets;});
        frame.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob)->applyHostInsets());frame.getViewTreeObserver().addOnGlobalLayoutListener(hostLayout);
        render();frame.post(()->{if(frame!=null){frame.requestApplyInsets();applyHostInsets();}});return frame;
    }
    @Override public void onStart(){
        super.onStart();started=true;restoreLoginDisplay();final int token=++lifecycleToken;
        reply=new Messenger(new Handler(Looper.getMainLooper(),m->{if(started&&token==lifecycleToken&&frame!=null)receive(m.getData(),m.what==CloudIpc.EVENT);return true;}));
        bindingContext=requireContext().getApplicationContext();
        try{boundRequested=bindingContext.bindService(new Intent(bindingContext,CloudService.class),connection,Context.BIND_AUTO_CREATE);}catch(RuntimeException e){boundRequested=false;}
        if(!boundRequested){note="云进程尚未连接，请重新打开存档页";updateStatus();}
    }
    @Override public void onStop(){
        saveScroll();clearSensitive();dismissDialogs();
        if(connected&&service!=null&&reply!=null){Bundle b=base();b.putLong("requestId",IDS.incrementAndGet());try{service.send(CloudIpc.request("unsubscribe",b,reply));}catch(RemoteException ignored){}}
        started=false;++lifecycleToken;pending.clear();latest.clear();listLoading=false;viewerLoading=false;
        if(boundRequested&&bindingContext!=null)try{bindingContext.unbindService(connection);}catch(IllegalArgumentException ignored){}
        boundRequested=false;connected=false;service=null;reply=null;bindingContext=null;super.onStop();
    }
    @Override public void onResume(){super.onResume();updateNotificationViews();}
    @Override public void onRequestPermissionsResult(int requestCode,String[] permissions,int[] grantResults){
        super.onRequestPermissionsResult(requestCode,permissions,grantResults);
        if(requestCode==CloudNotifications.REQUEST_CODE){notificationRequestPending=false;updateNotificationViews();}
    }
    @Override public void onDestroyView(){saveScroll();clearSensitive();dismissDialogs();if(frame!=null&&frame.getViewTreeObserver().isAlive())frame.getViewTreeObserver().removeOnGlobalLayoutListener(hostLayout);clearViews();frame=null;theme=null;super.onDestroyView();}
    @Override public void onSaveInstanceState(Bundle state){
        saveScroll();state.putString("screen",screen);state.putString("platform",platform);state.putString("farm",selectedFarm);state.putString("loginMethod",loginMethod);state.putString("viewerSource",viewerSource);state.putString("viewerTab",viewerTab);Bundle saved=new Bundle();
        for(Map.Entry<String,Integer> e:positions.entrySet())saved.putInt(e.getKey(),e.getValue());state.putBundle("scroll",saved);super.onSaveInstanceState(state);
    }
    /** The host calls this before its normal Back handling. */
    public boolean handleBack(){if(LIST.equals(screen))return false;if(LOGIN.equals(screen)&&!LOGIN_CHOOSE.equals(loginMethod))selectLoginMethod(LOGIN_CHOOSE);else if(VIEWER.equals(screen)||BACKUPS.equals(screen))navigate(FARM);else if(ADVANCED.equals(screen)||DIAGNOSTICS.equals(screen))navigate(MORE);else navigate(LIST);return true;}

    private final ServiceConnection connection=new ServiceConnection(){
        public void onServiceConnected(ComponentName n,IBinder binder){if(!started)return;service=new Messenger(binder);connected=true;send("subscribe",base(),false);refreshList();if(VIEWER.equals(screen))requestSaveDetails();updateStatus();}
        public void onServiceDisconnected(ComponentName n){connected=false;service=null;listLoading=false;pending.clear();latest.clear();note="云进程连接已断开，请重新打开存档页";if(VIEWER.equals(screen)){viewerLoading=false;viewerMessage="连接已断开，请重新打开存档页后再读取。";render();}else updateStatus();}
        public void onBindingDied(ComponentName n){onServiceDisconnected(n);}
        public void onNullBinding(ComponentName n){onServiceDisconnected(n);}
    };
    private static boolean validScreen(String s){return LIST.equals(s)||FARM.equals(s)||LOGIN.equals(s)||MORE.equals(s)||ADVANCED.equals(s)||DIAGNOSTICS.equals(s)||BACKUPS.equals(s)||VIEWER.equals(s);}
    private static String normalize(String s){return "mobile".equals(s)?"mobile":"desktop";}
    private String platformName(){return "mobile".equals(platform)?"手机版":"电脑版";}
    private static String platformLabel(String p){return "mobile".equals(p)?"手机版":"电脑版";}
    private String positionKey(){return screen+":"+platform+":"+(FARM.equals(screen)||BACKUPS.equals(screen)?selectedFarm:VIEWER.equals(screen)?selectedFarm+":"+viewerSource+":"+viewerTab:LOGIN.equals(screen)?loginMethod:"");}
    private void saveScroll(){if(scroll!=null)positions.put(positionKey(),scroll.getScrollY());}
    /** Account for only the portions of host chrome that actually overlap this container. */
    private void applyHostInsets(){
        if(frame==null||getActivity()==null||frame.getHeight()==0)return;
        View root=requireActivity().getWindow().getDecorView();int[] here=new int[2],window=new int[2];frame.getLocationOnScreen(here);root.getLocationOnScreen(window);
        int top=0,bottom=0;WindowInsets insets=frame.getRootWindowInsets();
        if(insets!=null){top=Math.max(0,window[1]+insets.getSystemWindowInsetTop()-here[1]);bottom=Math.max(0,here[1]+frame.getHeight()-(window[1]+root.getHeight()-insets.getSystemWindowInsetBottom()));}
        View nav=requireActivity().findViewById(0x7f08005f); // Original resource package remains com.game.cinderbox.
        if(nav!=null&&nav.isShown()&&nav.getHeight()>0){int[] bar=new int[2];nav.getLocationOnScreen(bar);boolean overlapsX=bar[0]<here[0]+frame.getWidth()&&bar[0]+nav.getWidth()>here[0];
            if(overlapsX&&bar[1]>=here[1]&&bar[1]<here[1]+frame.getHeight())bottom=Math.max(bottom,here[1]+frame.getHeight()-bar[1]);}
        top=Math.min(top,frame.getHeight());bottom=Math.min(bottom,Math.max(0,frame.getHeight()-top));
        if(frame.getPaddingTop()!=top||frame.getPaddingBottom()!=bottom)frame.setPadding(0,top,0,bottom);
    }
    private void navigate(String s){saveScroll();clearSensitive();screen=s;render();}
    private void render(){
        if(frame==null||theme==null)return;clearSensitive();clearViews();frame.removeAllViews();scroll=new ScrollView(requireContext());scroll.setFillViewport(true);
        page=new LinearLayout(requireContext());page.setOrientation(1);page.setPadding(dp(16),dp(16),dp(16),dp(24));scroll.addView(page,new ScrollView.LayoutParams(-1,-2));frame.addView(scroll,new FrameLayout.LayoutParams(-1,-1));
        if(LIST.equals(screen))renderList();else if(FARM.equals(screen))renderFarm();else if(LOGIN.equals(screen))renderLogin();else if(MORE.equals(screen))renderMore();else if(ADVANCED.equals(screen))renderAdvanced();else if(DIAGNOSTICS.equals(screen))renderDiagnostics();else if(VIEWER.equals(screen))renderViewer();else renderBackups();
        updateStatus();final int y=positions.containsKey(positionKey())?positions.get(positionKey()):0;final ScrollView target=scroll;target.post(()->{if(scroll==target)target.scrollTo(0,y);});
    }
    private void clearViews(){guarded.clear();scroll=null;page=null;farmList=null;guardCard=null;guardCodeControls=null;notificationCard=null;statusText=null;accountTitle=null;accountDetails=null;queueText=null;scheduleText=null;listSummary=null;loginStatus=null;guardStatus=null;guardTitle=null;notificationStatus=null;loginDiagnosticsText=null;accountAction=null;refreshButton=null;guardCodeSwitch=null;guardApprove=null;notificationAction=null;username=null;password=null;guard=null;qrImage=null;}

    private void renderList(){
        LinearLayout heading=new LinearLayout(requireContext());heading.setGravity(Gravity.CENTER_VERTICAL);heading.addView(label("存档",28,"text.primary",true),new LinearLayout.LayoutParams(0,-2,1));heading.addView(textButton("更多",v->navigate(MORE)),new LinearLayout.LayoutParams(-2,-2));page.addView(heading);
        LinearLayout c=card(page),accountRow=new LinearLayout(requireContext());accountRow.setGravity(Gravity.CENTER_VERTICAL);
        accountTitle=label("",16,"card.text",true);accountTitle.setSingleLine(true);accountTitle.setEllipsize(android.text.TextUtils.TruncateAt.END);
        accountRow.addView(accountTitle,new LinearLayout.LayoutParams(0,-2,1));accountAction=button("登录 Steam",v->{if(authenticated)navigate(MORE);else openLogin();},false);accountAction.setMinHeight(dp(40));accountAction.setMinimumHeight(dp(40));accountAction.setPadding(dp(16),dp(6),dp(16),dp(6));accountRow.addView(accountAction,new LinearLayout.LayoutParams(-2,-2));c.addView(accountRow);
        statusText=text(c,"",12,"card.textSecondary");statusText.setSingleLine(true);statusText.setEllipsize(android.text.TextUtils.TruncateAt.END);
        LinearLayout toolbar=new LinearLayout(requireContext());toolbar.setGravity(Gravity.CENTER_VERTICAL);Button selector=textButton(platformName()+" ▾",v->choosePlatform());selector.setContentDescription("选择存档平台，当前"+platformName());
        toolbar.addView(selector,new LinearLayout.LayoutParams(0,-2,1));refreshButton=textButton("刷新",v->refreshList());toolbar.addView(refreshButton,new LinearLayout.LayoutParams(-2,-2));page.addView(toolbar);
        text(page,"我的存档",16,"text.primary",true);listSummary=text(page,"",12,"text.secondary");farmList=new LinearLayout(requireContext());farmList.setOrientation(1);page.addView(farmList);renderRows();
        if(authenticated&&!steamId.equals(boundAccount)){LinearLayout setup=card(page);text(setup,"开始使用云存档",18,"card.text",true);text(setup,"先选择用于同步的 Steam 账号，再确认本机存档属于你。",14,"card.textSecondary");setup.addView(cardTextButton("设置同步账号",v->navigate(MORE)));}
    }
    private void renderRows(){
        if(farmList==null)return;farmList.removeAllViews();
        if(farms.isEmpty()){LinearLayout c=card(farmList);text(c,listLoading?"正在读取存档…":"还没有存档",18,"card.text",true);text(c,listLoading?"请稍候。":"登录 Steam 查看云端存档，或在设置中从原版复制存档。",14,"card.textSecondary");return;}
        for(Farm f:farms.values()){LinearLayout c=card(farmList);text(c,farmName(f.name),16,"card.text",true);String q=queueLabel(f.queue);text(c,presence(f)+(q.isEmpty()?"":" · "+q),14,"CONFLICT".equals(f.queue)?"status.warning":"card.textSecondary");
            c.setClickable(true);c.setFocusable(true);c.setContentDescription(farmName(f.name)+"，"+presence(f)+(q.isEmpty()?"":"，"+q)+"，查看详情");c.setOnClickListener(v->{selectedFarm=f.name;navigate(FARM);});}
    }
    private void renderFarm(){
        subheading("农场存档");Farm f=farms.get(selectedFarm);LinearLayout c=card(page);text(c,farmName(selectedFarm),24,"card.text",true);text(c,platformName()+" · "+(f==null?"请刷新列表":presence(f)),14,"card.textSecondary");
        if(f!=null&&!queueLabel(f.queue).isEmpty())text(c,queueLabel(f.queue),14,"CONFLICT".equals(f.queue)?"status.warning":"card.textSecondary");
        if(f!=null&&(f.local||f.cloud))page.addView(button("查看存档内容",v->openViewer(f.local?"local":"cloud"),false));
        LinearLayout transfer=card(page);text(transfer,"云端与本机",18,"card.text",true);
        if(f!=null&&f.cloud)transfer.addView(button("从 Steam 下载到本机",v->confirmTransfer(false),true));
        if(f!=null&&f.local)transfer.addView(button("上传本机存档到 Steam",v->confirmTransfer(true),true));
        if(f!=null&&"CONFLICT".equals(f.queue))transfer.addView(cardTextButton("选择要保留的版本",v->conflict()));
        page.addView(textButton("查看备份",v->{backups.clear();navigate(BACKUPS);Bundle b=base();b.putString("farm",selectedFarm);send("backups",b,true);}));
        statusText=text(page,friendlyMessage(lastResult),14,"text.secondary");
    }
    private void confirmTransfer(boolean upload){
        if(!requireAccount())return;final String f=selectedFarm,p=platform,id=steamId;
        confirm(upload?"上传到 Steam":"下载到本机",platformLabel(p)+" · "+farmName(f)+"\n"+(upload?"用本机版本替换此农场的云端版本。":"用云端版本替换此农场的本机版本。")+"替换前会备份，其他农场不会改变。",true,()->{if(f.equals(selectedFarm)&&sameIdentity(id,p))sync(upload?"LOCAL_WINS":"REMOTE_WINS");});
    }
    private void renderLogin(){
        page.addView(textButton(LOGIN_CHOOSE.equals(loginMethod)?"返回存档":"返回登录方式",v->handleBack()));text(page,LOGIN_CHOOSE.equals(loginMethod)?"登录 Steam":loginMethodTitle(),24,"text.primary",true);
        loginStatus=text(page,friendlyMessage(note),14,"text.secondary");page.addView(textButton("切到 Steam 后登录中断？",v->showBackgroundLoginHelp()));
        if(LOGIN_CHOOSE.equals(loginMethod)){
            renderLoginNotifications(page);
            text(page,"选择一种登录方式",18,"text.primary",true);
            loginOption("扫码登录","使用 Steam 手机应用扫描二维码。",LOGIN_QR);
            loginOption("密码登录·手机确认","输入账号密码，再去 Steam 手机应用批准。",LOGIN_APPROVE);
            loginOption("密码登录·验证码","输入账号密码，再填写手机或邮箱验证码。",LOGIN_GUARD);
            return;
        }
        LinearLayout c=card(page);
        if(LOGIN_QR.equals(loginMethod)){text(c,"使用 Steam 手机应用扫码",20,"card.text",true);qrImage=new ImageView(requireContext());qrImage.setAdjustViewBounds(true);qrImage.setScaleType(ImageView.ScaleType.FIT_CENTER);qrImage.setSaveEnabled(false);qrImage.setContentDescription("Steam 登录二维码，仅在本页显示");qrImage.setVisibility(View.GONE);
            LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(dp(224),dp(224));p.gravity=Gravity.CENTER_HORIZONTAL;p.topMargin=dp(12);p.bottomMargin=dp(12);c.addView(qrImage,p);
            c.addView(button("生成 / 刷新二维码",v->startQrLogin(),true));
        }else{text(c,LOGIN_APPROVE.equals(loginMethod)?"在 Steam 手机应用确认后，会自动完成登录。":"登录后填写 Steam 手机应用或邮箱收到的验证码。",14,"card.textSecondary");
            username=edit(c,"Steam 账号",InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);password=edit(c,"Steam 密码",InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
            c.addView(button("登录",v->startPasswordLogin(),true));
            LinearLayout g=guardCard=card(page);guardTitle=text(g,"登录验证",18,"card.text",true);guardStatus=text(g,guardPrompt(),14,"card.textSecondary");
            guardCodeControls=new LinearLayout(requireContext());guardCodeControls.setOrientation(1);g.addView(guardCodeControls,new LinearLayout.LayoutParams(-1,-2));guard=edit(guardCodeControls,"Steam Guard 验证码",InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS);guardCodeControls.addView(button("提交验证码",v->submitGuardCode(),true));
            g.addView(guardCodeSwitch=cardTextButton("改用验证码",v->switchToGuardCode()));guarded.add(guardCodeSwitch);
        }
        updateGuardViews();
    }
    private void loginOption(String title,String detail,String method){LinearLayout c=card(page,true);c.addView(cardTextButton(title,v->selectLoginMethod(method)));text(c,detail,14,"card.textSecondary");}
    private void renderMore(){
        subheading("存档设置");
        LinearLayout a=card(page);text(a,"Steam 账号",20,"card.text",true);accountTitle=text(a,"",18,"card.text");accountDetails=text(a,"",14,"card.textSecondary");a.addView(cardTextButton(authenticated?"查看登录方式":"登录 Steam",v->openLogin()));
        renderLoginNotifications(page);
        if(authenticated){
            LinearLayout setup=card(page);text(setup,"首次使用：确认同步账号",18,"card.text",true);
            if(!steamId.equals(boundAccount)){text(setup,"1. 使用当前 Steam 账号同步云存档。",14,"card.textSecondary");setup.addView(button("使用此 Steam 账号",v->confirmBind(),true));}
            else text(setup,"1. 当前 Steam 账号已用于云存档。",14,"card.textSecondary");
            if(!steamId.equals(boundAccount))text(setup,"2. 完成第1步后，再确认本机存档属于这个账号。",14,"card.textSecondary");
            else if("mobile".equals(platform)?localAccountMobileConfirmed:localAccountDesktopConfirmed)text(setup,"2. "+platformName()+"本机存档账号已确认。",14,"card.textSecondary");
            else {text(setup,"2. 如果本机已有存档，首次同步前确认它们属于这个账号。此步骤不会上传存档。",14,"card.textSecondary");setup.addView(cardTextButton("用此账号同步本地存档",v->confirmClaim()));}
        }
        LinearLayout c=card(page);text(c,"从原版带入存档 · 仅首次需要",18,"card.text",true);text(c,"仅首次从原版带入时使用，平时无需操作。复制"+platformName()+"的原版存档，已有同名农场会跳过。原版文件保留。",14,"card.textSecondary");c.addView(cardTextButton("从原版复制存档",v->confirmImport()));
        LinearLayout r=card(page);r.addView(cardTextButton("高级操作 · 日常无需使用",v->navigate(ADVANCED)));text(r,"批量同步、离线记录和连接诊断。",12,"card.textSecondary");
        if(authenticated){Button logout=textButton("退出 Steam 登录",v->confirm("退出 Steam 登录","退出当前账号。存档、备份和未完成的同步记录会保留。",true,()->send("logout",base(),true)));logout.setTextColor(uiColor("dialog.destructive"));page.addView(logout);}statusText=text(page,"",12,"text.secondary");
    }
    private void renderLoginNotifications(LinearLayout parent){
        LinearLayout notifications=notificationCard=card(parent);text(notifications,"登录通知",18,"card.text",true);notificationStatus=text(notifications,"",14,"card.textSecondary");notifications.addView(notificationAction=cardTextButton("通知设置",v->openLoginNotifications()));updateNotificationViews();
    }
    private void updateNotificationViews(){
        Context context=getContext();if(context==null||!isAdded()||notificationCard==null||notificationStatus==null||notificationAction==null)return;
        int state=CloudNotifications.state(context);notificationStatus.setText(CloudNotifications.description(state));notificationAction.setText(CloudNotifications.actionTitle(state));notificationAction.setEnabled(!notificationRequestPending);
        notificationCard.setVisibility(LOGIN.equals(screen)&&LOGIN_CHOOSE.equals(loginMethod)&&state==CloudNotifications.ENABLED?View.GONE:View.VISIBLE);
    }
    private void openLoginNotifications(){
        Context context=getContext();if(context==null||getActivity()==null||!isAdded()||!started||!(MORE.equals(screen)||LOGIN.equals(screen)&&LOGIN_CHOOSE.equals(loginMethod))||notificationRequestPending)return;
        boolean request=CloudNotifications.canRequestPermission(context,Build.VERSION.SDK_INT>=33&&shouldShowRequestPermissionRationale(CloudNotifications.PERMISSION));
        if(request&&CloudNotifications.markPermissionRequested(context)){
            notificationRequestPending=true;
            try{requestPermissions(new String[]{CloudNotifications.PERMISSION},CloudNotifications.REQUEST_CODE);}
            catch(RuntimeException ignored){notificationRequestPending=false;if(!CloudNotifications.openSettings(context))toast("无法打开通知设置，请在手机设置中找到本应用的通知。");}
        }else if(!CloudNotifications.openSettings(context))toast("无法打开通知设置，请在手机设置中找到本应用的通知。");
        updateNotificationViews();
    }
    private void renderAdvanced(){
        page.addView(textButton("返回设置",v->navigate(MORE)));text(page,"高级操作",24,"text.primary",true);text(page,"日常无需使用。仅在下列情况需要时操作。",14,"text.secondary");
        LinearLayout c=card(page);text(c,"批量同步",18,"card.text",true);text(c,"需要一次比较并同步"+platformName()+"的全部农场时使用，可能上传或下载。",14,"card.textSecondary");c.addView(cardTextButton("同步本平台全部农场",v->confirmPreflight()));
        LinearLayout a=card(page);text(a,"离线保存记录",18,"card.text",true);text(a,"仅当离线保存的内容还未分配账号，且两个平台的记录都属于你时使用。",14,"card.textSecondary");a.addView(cardTextButton("将未分配的离线记录交给此账号",v->confirmAdopt()));
        LinearLayout r=card(page);text(r,"同步没有完成时",18,"card.text",true);text(r,"网络恢复后仍未继续同步时，可手动重试。",14,"card.textSecondary");r.addView(cardTextButton("重试未完成的同步",v->confirmRetry()));r.addView(cardTextButton("修复后台重试安排",v->send("scheduleRetry",base(),true)));r.addView(cardTextButton("查看连接诊断",v->{navigate(DIAGNOSTICS);send("status",base(),true);}));
    }
    private void renderDiagnostics(){
        subheading("诊断信息");LinearLayout c=card(page);text(c,"连接与账号",20,"card.text",true);accountTitle=text(c,"",16,"card.text");accountDetails=text(c,"",14,"card.textSecondary");statusText=text(c,"",14,"card.textSecondary");text(c,"待同步任务",16,"card.text",true);queueText=text(c,"",14,"card.textSecondary");text(c,"后台调度",16,"card.text",true);scheduleText=text(c,"",14,"card.textSecondary");
        LinearLayout login=card(page);text(login,"登录后台保护",18,"card.text",true);loginDiagnosticsText=text(login,"",12,"card.textSecondary");login.addView(cardTextButton("复制登录诊断",v->copyLoginDiagnostics()));login.addView(cardTextButton("后台登录帮助",v->showBackgroundLoginHelp()));
        page.addView(textButton("刷新诊断",v->send("status",base(),true)));text(page,"调度请求获系统接受不代表任务已执行，仍受网络和系统后台策略限制。此页不显示二维码、密码、验证码或令牌。",12,"text.secondary");
    }
    private void showBackgroundLoginHelp(){
        if(!started||!isAdded()||getContext()==null)return;
        AlertDialog dialog=new AlertDialog.Builder(requireContext()).setTitle("后台登录帮助").setMessage(CloudBackgroundLogin.advice())
            .setNegativeButton("返回",null).setNeutralButton("复制登录诊断",(d,w)->copyLoginDiagnostics())
            .setPositiveButton("打开应用设置",(d,w)->{if(started&&isAdded()&&!CloudBackgroundLogin.openSettings(getContext()))toast("请在手机设置中找到本应用，查看省电策略或后台运行设置。");}).create();
        showDialog(dialog,false);
    }
    private void copyLoginDiagnostics(){
        if(!started||!isAdded()||getContext()==null)return;
        if(loginDiagnostics.isEmpty()){toast("请等待云进程连接后再复制诊断。");return;}
        toast(CloudBackgroundLogin.copyDiagnostics(getContext(),loginDiagnostics)?"登录诊断已复制，不含账号和登录凭据":"无法复制诊断，请稍后重试");
    }
    private void restoreLoginDisplay(){qrWanted=LOGIN.equals(screen)&&LOGIN_QR.equals(loginMethod);}
    private void renderBackups(){
        subheading("备份与恢复");text(page,farmName(selectedFarm)+" · "+platformName(),16,"text.primary",true);text(page,"这里是当前账号下此农场的本机备份。仅在需要找回旧版本时使用，平时无需恢复。",12,"text.secondary");
        if(backups.isEmpty()){LinearLayout c=card(page);text(c,"暂无可恢复备份，或正在读取…",14,"card.textSecondary");}else for(String id:backups){LinearLayout c=card(page);text(c,id,14,"card.text",true);c.addView(cardTextButton("恢复此备份",v->confirmRestore(id)));}
        page.addView(textButton("刷新备份",v->{Bundle b=base();b.putString("farm",selectedFarm);send("backups",b,true);}));statusText=text(page,friendlyMessage(lastResult),12,"text.secondary");
    }
    private static boolean validViewerTab(String tab){return "farmer".equals(tab)||"relationships".equals(tab)||"animals".equals(tab)||"bundles".equals(tab)||"museum".equals(tab)||"crafting".equals(tab);}
    private static String viewerCategory(String key){return "skills".equals(key)?"farmer":"cooking".equals(key)?"crafting":key;}
    private static String viewerTabTitle(String tab){switch(tab){case"relationships":return"人际关系";case"animals":return"动物";case"bundles":return"社区中心";case"museum":return"博物馆";case"crafting":return"制作";default:return"农场主";}}
    private void openViewer(String source){viewerSource="cloud".equals(source)?"cloud":"local";viewerTab="farmer";viewerSections.clear();viewerTitle="";viewerMessage="";navigate(VIEWER);requestSaveDetails();}
    private void requestSaveDetails(){
        if(!VIEWER.equals(screen)||selectedFarm.isEmpty())return;viewerLoading=true;viewerMessage="";Bundle b=base();b.putString("farm",selectedFarm);b.putString("source",viewerSource);
        if(!send("saveDetails",b,true)){viewerLoading=false;viewerMessage="暂时无法读取，请重新打开存档页。";}render();
    }
    private void selectViewerSource(String source){if(!"local".equals(source)&&!"cloud".equals(source)||source.equals(viewerSource))return;saveScroll();viewerSource=source;viewerSections.clear();viewerTitle="";requestSaveDetails();}
    private void selectViewerTab(String tab){if(!validViewerTab(tab)||tab.equals(viewerTab))return;saveScroll();viewerTab=tab;render();}
    private void acceptSaveDetails(Bundle b){
        viewerLoading=false;viewerSections.clear();viewerTitle=b.getString("detailsTitle",farmName(selectedFarm));viewerMessage="ERROR".equals(b.getString("status",""))?friendlyMessage(b.getString("message","无法读取此存档")):"";
        ArrayList<Bundle> sections=b.getParcelableArrayList("sections");if(viewerMessage.isEmpty()&&sections!=null)for(Bundle section:sections)if(section!=null)viewerSections.add(new Bundle(section));if(VIEWER.equals(screen))render();
    }
    private void renderViewer(){
        subheading("存档内容");text(page,viewerTitle.isEmpty()?farmName(selectedFarm):viewerTitle,20,"text.primary",true);text(page,("cloud".equals(viewerSource)?"Steam 云端版本":"本机版本")+" · 只读查看",14,"text.secondary");
        LinearLayout sources=new LinearLayout(requireContext());sources.setGravity(Gravity.CENTER_VERTICAL);
        Button local="local".equals(viewerSource)?button("本机",v->selectViewerSource("local"),false):textButton("本机",v->selectViewerSource("local"));
        Button cloud="cloud".equals(viewerSource)?button("Steam 云端",v->selectViewerSource("cloud"),false):textButton("Steam 云端",v->selectViewerSource("cloud"));sources.addView(local,new LinearLayout.LayoutParams(0,-2,1));sources.addView(cloud,new LinearLayout.LayoutParams(0,-2,1));page.addView(sources);
        if(viewerLoading){LinearLayout c=card(page);text(c,"正在读取存档内容…",16,"card.text");return;}
        if(!viewerMessage.isEmpty()||viewerSections.isEmpty()){LinearLayout c=card(page);text(c,viewerMessage.isEmpty()?"暂时没有可显示的内容":viewerMessage,16,"card.text");c.addView(cardTextButton("重新读取",v->requestSaveDetails()));return;}
        HorizontalScrollView tabs=new HorizontalScrollView(requireContext());tabs.setHorizontalScrollBarEnabled(false);LinearLayout row=new LinearLayout(requireContext());Button selectedTab=null;
        for(String tab:new String[]{"farmer","relationships","animals","bundles","museum","crafting"}){Button b=tab.equals(viewerTab)?button(viewerTabTitle(tab),v->selectViewerTab(tab),false):textButton(viewerTabTitle(tab),v->selectViewerTab(tab));if(tab.equals(viewerTab))selectedTab=b;row.addView(b,new LinearLayout.LayoutParams(-2,-2));}tabs.addView(row);page.addView(tabs);revealViewerTab(tabs,selectedTab);
        boolean shown=false;for(Bundle section:viewerSections){if(!viewerTab.equals(viewerCategory(section.getString("key",""))))continue;shown=true;LinearLayout c=card(page);text(c,section.getString("title",viewerTabTitle(viewerTab)),18,"card.text",true);ArrayList<Bundle> rows=section.getParcelableArrayList("rows");
            if(rows==null||rows.isEmpty())text(c,"存档中没有记录",14,"card.textSecondary");else for(Bundle detail:rows)if(detail!=null)text(c,detail.getString("label","")+"："+detail.getString("value","未记录"),14,"card.text");
            if(section.getBoolean("truncated",false))text(c,"内容较多，仅显示前一部分。",12,"card.textSecondary");
        }if(!shown){LinearLayout c=card(page);text(c,"存档中没有这类记录",14,"card.textSecondary");}
    }
    private void revealViewerTab(final HorizontalScrollView tabs,final View selected){
        if(selected==null)return;tabs.addOnLayoutChangeListener(new View.OnLayoutChangeListener(){
            @Override public void onLayoutChange(View v,int l,int t,int r,int b,int ol,int ot,int or,int ob){
                if(tabs.getWidth()<=0||selected.getWidth()<=0)return;tabs.scrollTo(Math.max(0,selected.getLeft()-(tabs.getWidth()-selected.getWidth())/2),0);tabs.removeOnLayoutChangeListener(this);
            }
        });
    }
    private void subheading(String title){page.addView(textButton(VIEWER.equals(screen)||BACKUPS.equals(screen)?"返回农场":DIAGNOSTICS.equals(screen)?"返回设置":"返回存档",v->handleBack()));text(page,title,24,"text.primary",true);}
    private void openLogin(){loginMethod=LOGIN_CHOOSE;navigate(LOGIN);}
    private static boolean validLoginMethod(String method){return LOGIN_CHOOSE.equals(method)||LOGIN_QR.equals(method)||LOGIN_APPROVE.equals(method)||LOGIN_GUARD.equals(method);}
    private boolean isCredentialMethod(){return LOGIN_APPROVE.equals(loginMethod)||LOGIN_GUARD.equals(loginMethod);}
    private String loginMethodTitle(){return LOGIN_QR.equals(loginMethod)?"扫码登录":LOGIN_APPROVE.equals(loginMethod)?"密码登录·手机确认":LOGIN_GUARD.equals(loginMethod)?"密码登录·验证码":"选择登录方式";}
    private void selectLoginMethod(String method){if(!validLoginMethod(method))return;saveScroll();clearSensitive();loginMethod=method;render();}
    private boolean prepareAuthentication(Bundle b){try{long token=CloudService.prepareAuthentication(requireContext());b.putLong("authForegroundToken",token);b.putBoolean("authForegroundPrepared",true);return true;}catch(RuntimeException e){toast("无法开始登录，请回到应用后重试");return false;}}
    private void startQrLogin(){if(!LOGIN_QR.equals(loginMethod))return;Bundle b=base();if(!prepareAuthentication(b))return;b.putBoolean("refresh",true);send("qr",b,true);}
    private void startPasswordLogin(){
        if(!isCredentialMethod())return;String name=username==null?"":username.getText().toString().trim(),secret=password==null?"":password.getText().toString();if(name.isEmpty()||secret.isEmpty()){toast("请输入账号与密码");return;}
        Bundle b=base();if(!prepareAuthentication(b)){password.setText("");return;}b.putString("username",name);b.putString("password",secret);b.putString("loginMethod",loginMethod);password.setText("");
        if(send("login",b,true)){guardKind="";guardDetail="";}b.remove("password");b.remove("username");updateGuardViews();
    }
    private void submitGuardCode(){if(!LOGIN_GUARD.equals(loginMethod)||!isCodeChallenge())return;String code=guard==null?"":guard.getText().toString().trim();if(code.isEmpty()){toast("请输入验证码");return;}Bundle b=base();b.putString("code",code);guard.setText("");send("guard",b,true);b.remove("code");}
    private void confirmMobileApproval(){if(!LOGIN_APPROVE.equals(loginMethod)||!"DEVICE_CONFIRMATION".equals(guardKind))return;Bundle b=base();b.putBoolean("useCode",false);send("approve",b,true);}
    private void switchToGuardCode(){if(!LOGIN_APPROVE.equals(loginMethod)||!canUseGuardCode())return;Bundle b=base();b.putBoolean("useCode",true);if(send("approve",b,true))selectLoginMethod(LOGIN_GUARD);}
    private boolean isCodeChallenge(){return "DEVICE_CODE".equals(guardKind)||"EMAIL_CODE".equals(guardKind);}
    private void updateGuardViews(){
        boolean approval=LOGIN_APPROVE.equals(loginMethod)&&"DEVICE_CONFIRMATION".equals(guardKind),code=LOGIN_GUARD.equals(loginMethod)&&isCodeChallenge();
        if(guardCard!=null)guardCard.setVisibility(approval||code?View.VISIBLE:View.GONE);if(guardCodeControls!=null)guardCodeControls.setVisibility(code?View.VISIBLE:View.GONE);
        if(guardApprove!=null)guardApprove.setVisibility(View.GONE);if(guardCodeSwitch!=null)guardCodeSwitch.setVisibility(approval&&canUseGuardCode()?View.VISIBLE:View.GONE);if(guardStatus!=null)guardStatus.setText(guardPrompt());if(guardTitle!=null)guardTitle.setText(approval?"请在手机确认":"输入验证码");
    }
    private void choosePlatform(){AlertDialog d=new AlertDialog.Builder(requireContext()).setTitle("选择存档平台").setAdapter(adapter(new String[]{"电脑版","手机版"}),(dialog,which)->{String p=which==1?"mobile":"desktop";if(p.equals(platform))return;saveScroll();platform=p;selectedFarm="";invalidate();pending.clear();latest.clear();screen=LIST;render();refreshList();}).setNegativeButton("取消",null).create();showDialog(d,false);}

    private void confirmBind(){
        if(!authenticated||steamId.isEmpty()){toast("请先完成 Steam 登录");return;}final String id=steamId;
        confirm("使用此 Steam 账号","电脑版与手机版的云存档将使用当前账号（SteamID "+id+"）。其他账号的备份和未完成记录不会转移。",false,()->{if(!authenticated||!id.equals(steamId)){toast("账号已变化，请重新确认");return;}Bundle b=base();b.putString("steamId",id);send("bind",b,true);});
    }
    private void confirmClaim(){
        if(!requireAccount())return;final String id=steamId,p=platform;confirm("用此账号同步本地存档","请确认："+platformLabel(p)+"在本机的全部农场都属于当前 Steam 账号（"+id+"）。\n这不是只针对当前农场；另一个平台不受影响。此步骤只登记账号，不会上传存档，也不会转移旧账号的记录。",false,()->{if(!sameIdentity(id,p))return;Bundle b=base();b.putString("steamId",id);send("claim",b,true);});
    }
    private void confirmImport(){final String p=platform;confirm("从原版复制存档","复制"+platformLabel(p)+"原版的全部普通农场存档，已有同名农场会跳过。原版文件不会被移动或修改，快速存档不复制。此操作不会上传。",false,()->{if(p.equals(platform))send("import",base(),true);});}
    private void confirmPreflight(){final String p=platform;confirm("同步本平台全部农场","比较"+platformLabel(p)+"的全部本机和云端农场，按各自变化上传或下载。双方都有变化时会要求选择版本。游戏运行时不会下载。",false,()->{if(p.equals(platform))send("preflight",base(),true);});}
    private void confirmAdopt(){
        if(!requireAccount())return;final String id=steamId;confirm("分配离线保存记录","将电脑版与手机版、全部农场的所有未分配离线保存记录交给当前账号（"+id+"）等待同步，不仅是当前平台或农场。\n仅当这些记录全部属于你时继续；混有其他账号内容请取消。有版本冲突时仍会要求你选择。",false,()->{if(!authenticated||!id.equals(steamId)){toast("账号已变化，请重新确认");return;}send("adopt",base(),true);});
    }
    private void confirmRetry(){confirm("重试未完成的同步","重试当前账号在电脑版与手机版、全部农场的未完成同步，不仅是当前农场。版本冲突仍需单独选择。",false,()->send("retry",base(),true));}
    private void confirmRestore(String id){final String p=platform,f=selectedFarm,a=account;confirm("恢复此农场本机备份",platformLabel(p)+" · "+farmName(f)+"\n恢复备份 "+id+"，替换前会备份当前本机版本。其他农场不会改变。恢复后不会立即上传到 Steam，下次同步会重新比较。",true,()->{if(!p.equals(platform)||!f.equals(selectedFarm)||!a.equals(account)){toast("账号或存档已变化，请重新选择");return;}Bundle b=base();b.putString("farm",f);b.putString("backupId",id);send("restore",b,true);});}
    private boolean requireAccount(){if(!authenticated||steamId.isEmpty()||!steamId.equals(boundAccount)){toast("请先登录并绑定当前 Steam 账号");return false;}return true;}
    private boolean sameIdentity(String id,String p){if(!authenticated||!id.equals(steamId)||!p.equals(platform)){toast("账号或平台已变化，请重新确认");return false;}return true;}
    private void conflict(){
        if(selectedFarm.isEmpty()||!requireAccount())return;final String f=selectedFarm,p=platform,id=steamId;AlertDialog d=new AlertDialog.Builder(requireContext()).setTitle("选择要保留的版本").setMessage(platformLabel(p)+" · "+farmName(f)+"\n替换前会备份，并再次核对云端。请根据实际内容选择，游戏天数相同也可能是不同版本。")
            .setNegativeButton("取消",null).setNeutralButton("保留本机版本",(x,w)->confirm("用本机版本替换云端",platformLabel(p)+" · "+farmName(f)+"\n上传本机存档，替换此农场的 Steam 云端版本。其他农场不会改变。",true,()->{if(f.equals(selectedFarm)&&sameIdentity(id,p))sync("LOCAL_WINS");}))
            .setPositiveButton("保留云端版本",(x,w)->confirm("用云端版本替换本机",platformLabel(p)+" · "+farmName(f)+"\n下载 Steam 云端存档，替换此农场的本机版本。其他农场不会改变。",true,()->{if(f.equals(selectedFarm)&&sameIdentity(id,p))sync("REMOTE_WINS");})).create();showDialog(d,false);
    }
    private void sync(String policy){if(selectedFarm.isEmpty()){toast("请先选择农场");return;}Bundle b=base();b.putString("farm",selectedFarm);b.putString("policy",policy);send("sync",b,true);}

    private Bundle base(){Bundle b=new Bundle();b.putString("platform",platform);return b;}
    private boolean send(String op,Bundle values,boolean tracked){
        if(!started||!connected||service==null||reply==null){if(!"subscribe".equals(op))toast("云进程尚未连接");return false;}Bundle b=new Bundle(values);long id=IDS.incrementAndGet();b.putLong("requestId",id);b.putString("platform",platform);
        if(!"subscribe".equals(op)&&!account.isEmpty())b.putString("expectedAccount",account);
        if(tracked){pending.put(id,new Pending(op,platform,b.getString("farm",""),account,b.getString("source","")));latest.put(op,id);}
        try{if("qr".equals(op))qrWanted=true;service.send(CloudIpc.request(op,b,reply));return true;}catch(RemoteException e){if("qr".equals(op))qrWanted=false;pending.remove(id);connected=false;note="云进程连接中断";listLoading=false;updateStatus();toast(note);return false;}
    }
    private void refreshList(){if(!connected)return;listLoading=true;listMessage="正在读取标准存档…";if(!send("list",base(),true))listLoading=false;if(LIST.equals(screen)){renderRows();updateStatus();}}
    private void invalidate(){farms.clear();backups.clear();viewerSections.clear();viewerTitle="";viewerMessage="账号或平台已变化，请重新读取";viewerLoading=false;listLoaded=false;cloudKnown=false;listLoading=false;lastListAt=0;listMessage="请刷新存档列表";}
    private void receive(Bundle b,boolean event){
        String op=b.getString("op","");if(event){if("status".equals(op))receiveStatus(b);return;}long id=b.getLong("requestId",Long.MIN_VALUE);Pending p=pending.remove(id);
        if(p==null||!p.op.equals(op)||!Long.valueOf(id).equals(latest.get(op))||!p.platform.equals(platform)||!p.platform.equals(b.getString("platform",""))||!p.farm.equals(b.getString("farm","")))return;
        if(!"bind".equals(op)&&!p.account.equals(b.getString("account","unbound"))){if("list".equals(op))listLoading=false;send("subscribe",base(),false);return;}if(!p.farm.isEmpty()&&!p.farm.equals(selectedFarm))return;
        String status=b.getString("status",""),message=b.getString("message","");if("status".equals(op)){receiveStatus(b);return;}
        if("saveDetails".equals(op)){if(!VIEWER.equals(screen)||!p.source.equals(viewerSource)||b.containsKey("detailsSource")&&!p.source.equals(b.getString("detailsSource","")))return;acceptSaveDetails(b);return;}
        lastResult=message;
        if("list".equals(op)){listLoading=false;listLoaded=!"ERROR".equals(status);listMessage=message;lastListAt=System.currentTimeMillis();cloudKnown=b.getBoolean("cloudKnown",false);farms.clear();ArrayList<Bundle> details=b.getParcelableArrayList("farmDetails");
            if(details!=null)for(Bundle d:details){String name=d.getString("farm","");if(!name.isEmpty())farms.put(name,new Farm(name,d.getBoolean("localPresent"),d.getBoolean("cloudKnown",cloudKnown),d.getBoolean("cloudPresent"),d.getString("queueState","")));}
            ArrayList<String> names=b.getStringArrayList("farms");if(names!=null)for(String n:names)if(!farms.containsKey(n))farms.put(n,new Farm(n,false,false,false,""));
            if(LIST.equals(screen)||FARM.equals(screen)){saveScroll();render();}if("ERROR".equals(status))toast(message);return;}
        if("backups".equals(op)){backups.clear();ArrayList<String> items=b.getStringArrayList("backups");if(items!=null)backups.addAll(items);if(BACKUPS.equals(screen)){saveScroll();render();}}
        if("ERROR".equals(status)||"CONFLICT".equals(status)||"BIND_REQUIRED".equals(status))showMessage("CONFLICT".equals(status)?"请选择存档版本":"操作提示",friendlyMessage(message));else if(!message.isEmpty())toast(friendlyMessage(message));
        if(!"login".equals(op)&&!"qr".equals(op)&&!"guard".equals(op)&&!"approve".equals(op)&&!"backups".equals(op)&&!"scheduleRetry".equals(op))refreshList();updateStatus();
    }
    private void receiveStatus(Bundle b){
        if(b.containsKey("loginDiagnostics"))loginDiagnostics=b.getString("loginDiagnostics","");
        if(!"OK".equals(b.getString("status","OK"))){note=b.getString("message",note);updateStatus();return;}
        String next=b.getString("account",b.getString("boundAccount","unbound")),nextSteam=b.getString("steamId","");boolean nextAuth=b.getBoolean("authenticated",false);boolean changed=!account.equals(next)||!steamId.equals(nextSteam)||authenticated!=nextAuth;String oldQueue=queue;
        boolean desktopConfirmed=b.getBoolean("localAccountDesktopConfirmed",false),mobileConfirmed=b.getBoolean("localAccountMobileConfirmed",false),setupChanged=desktopConfirmed!=localAccountDesktopConfirmed||mobileConfirmed!=localAccountMobileConfirmed;localAccountDesktopConfirmed=desktopConfirmed;localAccountMobileConfirmed=mobileConfirmed;
        account=next;steamId=nextSteam;accountName=b.getString("accountName",b.getString("steamName",""));authenticated=nextAuth;boundAccount=b.getString("boundAccount",account);busy=b.getBoolean("busy",false);note=b.getString("message",note);queue=b.getString("queue","");scheduler=b.getString("scheduler","尚未确认");
        if(changed){saveScroll();clearSensitive();guardKind="";guardDetail="";pending.clear();latest.clear();invalidate();dismissDialogs();if(authenticated&&LOGIN.equals(screen))screen=LIST;if(!LOGIN.equals(screen))render();if(connected)refreshList();}
        else {if(setupChanged&&MORE.equals(screen))render();if(!oldQueue.equals(queue)&&connected&&!listLoading)refreshList();}
        if(b.containsKey("guard")){guardKind=b.getString("guard","");guardDetail=b.getString("guardDetail","");}
        if(b.containsKey("qr")&&qrWanted&&LOGIN.equals(screen)&&LOGIN_QR.equals(loginMethod)&&!authenticated)showQr(b.getString("qr",""));updateStatus();
    }
    private void updateStatus(){
        if(frame==null||theme==null)return;if(accountTitle!=null)accountTitle.setText(authenticated?(accountName.isEmpty()?"Steam 已登录":accountName):"尚未登录 Steam");
        if(accountDetails!=null)accountDetails.setText(DIAGNOSTICS.equals(screen)?"SteamID："+steamId+"\n同步账号："+boundAccount:authenticated?(steamId.equals(boundAccount)?"已用于云存档同步":"还未设置为同步账号"):"登录后可查看 Steam 云存档");
        String visibleNote=DIAGNOSTICS.equals(screen)?note+"\n"+lastResult:LIST.equals(screen)?(busy?"正在同步存档…":authenticated?"Steam 云端已连接":"可先查看本机存档"):(FARM.equals(screen)||BACKUPS.equals(screen))&&!lastResult.isEmpty()?friendlyMessage(lastResult):friendlyMessage(note);
        if(accountAction!=null)accountAction.setText(authenticated?"账号设置":"登录 Steam");if(statusText!=null)statusText.setText(visibleNote);if(loginStatus!=null)loginStatus.setText(friendlyMessage(note));updateGuardViews();
        if(queueText!=null)queueText.setText(queue.isEmpty()?"当前没有已记录的待处理快照":queue);if(scheduleText!=null)scheduleText.setText(scheduler);
        if(loginDiagnosticsText!=null)loginDiagnosticsText.setText(CloudBackgroundLogin.deviceReport(getContext())+"\n\n"+(loginDiagnostics.isEmpty()?"正在读取登录诊断…":loginDiagnostics));
        if(listSummary!=null){String time=lastListAt==0?"":" · "+DateFormat.getTimeInstance(DateFormat.SHORT).format(new Date(lastListAt));listSummary.setText((listLoading?"正在刷新…":listLoaded?(cloudKnown?"本机与 Steam 云端":"本机存档 · 云端尚未读取"):friendlyMessage(listMessage))+time);}
        if(refreshButton!=null)refreshButton.setEnabled(connected&&!listLoading);for(Button b:guarded){b.setEnabled(connected&&!busy);b.setAlpha(connected&&!busy?1f:theme.number("disabled",.4f));}
    }
    private boolean canUseGuardCode(){return "DEVICE_CONFIRMATION".equals(guardKind)&&"canUseCode=true".equals(guardDetail);}
    private String guardPrompt(){
        if("DEVICE_CONFIRMATION".equals(guardKind))return "请打开 Steam 手机应用，批准这次登录。确认后会自动继续。"+(canUseGuardCode()?"也可选择下方“改用验证码”。":"");
        if("DEVICE_CODE".equals(guardKind)||"EMAIL_CODE".equals(guardKind))return ("previousCodeWasIncorrect=true".equals(guardDetail)?"上次验证码不正确，请重新输入。":"")+("DEVICE_CODE".equals(guardKind)?"请输入 Steam 手机应用中的 Steam Guard 验证码。":"请输入 Steam 发送到邮箱的验证码。");
        return "请按 Steam 的提示完成验证。";
    }
    private static String farmName(String s){int p=s.lastIndexOf('_');return p>0?s.substring(0,p):s.isEmpty()?"未选择农场":s;}
    private static String presence(Farm f){return(f.local?"本机有存档":"本机未下载")+" · "+(!f.known?"云端未读取":f.cloud?"Steam 云端有存档":"云端还没有");}
    private static String queueLabel(String s){if("CONFLICT".equals(s))return"两个版本都有变化，请选择保留哪个";if("ERROR".equals(s))return"上次同步未完成，可稍后重试";if("PENDING".equals(s))return"等待同步";if("UNBOUND".equals(s))return"离线保存尚未选择同步账号";if("STALE".equals(s))return"有旧的离线记录，下次同步会重新比较";if("DONE".equals(s))return"已同步";return"";}
    private static String friendlyMessage(String raw){
        if(raw==null||raw.trim().isEmpty())return "";String s=raw.trim();
        if(s.matches("已登录 .+，SteamID [1-9][0-9]{14,19}"))return "Steam 已连接";
        s=s.replaceFirst("^[A-Z][A-Z_0-9]+[：:]\\s*","");
        if(s.equals("Sign in to Steam Cloud"))return "请选择一种方式登录 Steam";if(s.equals("Cloud session can be restored")||s.equals("正在恢复云会话"))return "正在恢复 Steam 登录…";
        if(s.equals("Connected to Steam Cloud"))return "Steam 云端已连接";if(s.equals("Connecting to Steam"))return "正在连接 Steam…";
        if(s.equals("Authenticating with Steam"))return "正在验证账号…";if(s.equals("Opening Steam session"))return "正在完成登录…";
        if(s.equals("Approve this login in Steam or choose a code"))return "请在 Steam 手机应用批准登录";if(s.equals("Steam Guard code required"))return "请输入 Steam 验证码";if(s.equals("Scan with the Steam mobile application"))return "请使用 Steam 手机应用扫码";
        if(s.contains("A cloud operation is already in progress"))return "正在处理另一个操作，请稍后再试";if(s.contains("No internet connection"))return "网络未连接，请联网后重试";
        if(s.contains("InvalidPassword")||s.toLowerCase(Locale.ROOT).contains("invalid password"))return "账号或密码不正确，请重新输入";
        if(s.contains("QR login expired"))return "二维码已过期，请重新生成";if(s.contains("QR login failed"))return "扫码登录未完成，请重新生成二维码";
        if(s.contains("Could not connect to Steam")||s.contains("Steam disconnected during login"))return "与 Steam 的连接中断，请检查网络后重试";
        if(s.contains("Your device date and time are incorrect"))return "设备日期或时间不正确，请开启自动设置时间";
        return s.replace("desktop","电脑版").replace("mobile","手机版").replace("SavesCloud","云存档目录").replace("SaveGameInfo","存档信息文件").replace("baseline","上次同步记录").replace("generation","保存版本").replace("DEVICE_CONFIRMATION","手机确认").replace("DEVICE_CODE","手机验证码").replace("EMAIL_CODE","邮箱验证码");
    }
    private int uiColor(String role){return theme.color(role);}
    private Drawable uiDrawable(String role,float radius){return theme.drawable(requireContext(),role,radius);}

    private void showQr(String url){
        clearQr();if(qrImage==null)return;if(url==null||url.trim().isEmpty()){if(loginStatus!=null)loginStatus.setText("正在等待 Steam 提供登录二维码…");return;}
        try{int size=512;BitMatrix m=new QRCodeWriter().encode(url,BarcodeFormat.QR_CODE,size,size);int[] pixels=new int[size*size];for(int y=0;y<size;y++)for(int x=0;x<size;x++)pixels[y*size+x]=m.get(x,y)?0xff000000:0xffffffff;qrBitmap=Bitmap.createBitmap(pixels,size,size,Bitmap.Config.ARGB_8888);qrImage.setImageBitmap(qrBitmap);qrImage.setVisibility(View.VISIBLE);if(loginStatus!=null)loginStatus.setText("用 Steam 手机应用扫码，并在手机上确认登录");}catch(Exception e){if(loginStatus!=null)loginStatus.setText("二维码渲染失败，请刷新或改用账号密码登录");}
    }
    private void clearQr(){if(qrImage!=null){qrImage.setImageDrawable(null);qrImage.setVisibility(View.GONE);}if(qrBitmap!=null){qrBitmap.recycle();qrBitmap=null;}}
    private void clearSensitive(){qrWanted=false;if(username!=null)username.setText("");if(password!=null)password.setText("");if(guard!=null)guard.setText("");clearQr();}
    private TextView label(String value,float size,String role,boolean bold){TextView t=new TextView(requireContext());t.setText(value);t.setTextSize(size);t.setTextColor(uiColor(role));t.setTypeface(Typeface.create(bold?"sans-serif-medium":"sans-serif",bold?Typeface.BOLD:Typeface.NORMAL));return t;}
    private TextView text(LinearLayout parent,String value,float size,String role){return text(parent,value,size,role,false);}
    private TextView text(LinearLayout parent,String value,float size,String role,boolean bold){TextView t=label(value,size,role,bold);t.setPadding(0,dp(4),0,dp(4));parent.addView(t,new LinearLayout.LayoutParams(-1,-2));return t;}
    private LinearLayout card(LinearLayout parent){return card(parent,false);}
    private LinearLayout card(LinearLayout parent,boolean outlined){LinearLayout c=new LinearLayout(requireContext());c.setOrientation(1);c.setPadding(dp(16),dp(12),dp(16),dp(12));Drawable bg=uiDrawable("card.background",theme.number("card.cornerRadius",12));if(outlined&&bg instanceof GradientDrawable)((GradientDrawable)bg).setStroke(dp(Math.max(1,theme.number("card.strokeWidth",2))),uiColor("card.stroke"));c.setBackground(bg);c.setElevation(dp(theme.number("card.elevation",0)));LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);p.topMargin=dp(8);p.bottomMargin=dp(8);parent.addView(c,p);return c;}
    private Button button(String title,View.OnClickListener listener,boolean protect){Button b=new Button(requireContext());b.setText(title);b.setAllCaps(false);b.setTextSize(14);b.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));b.setTextColor(uiColor("button.text"));b.setBackground(uiDrawable("button.background",theme.number("button.cornerRadius",28)));b.setMinHeight(dp(48));b.setMinimumHeight(dp(48));b.setPadding(dp(16),dp(10),dp(16),dp(10));b.setElevation(0);b.setOnClickListener(listener);LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);p.topMargin=dp(6);p.bottomMargin=dp(6);b.setLayoutParams(p);if(protect)guarded.add(b);return b;}
    private Button textButton(String title,View.OnClickListener listener){return textButton(title,listener,"app.icon");}
    private Button cardTextButton(String title,View.OnClickListener listener){return textButton(title,listener,"text.accent");}
    private Button textButton(String title,View.OnClickListener listener,String role){Button b=button(title,listener,false);b.setTextColor(uiColor(role));b.setBackgroundColor(android.graphics.Color.TRANSPARENT);b.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);return b;}
    private EditText edit(LinearLayout parent,String hint,int type){EditText e=new EditText(requireContext());e.setHint(hint);e.setInputType(type);e.setSingleLine();e.setTextSize(16);e.setTextColor(uiColor("card.text"));e.setHintTextColor(uiColor("card.textSecondary"));e.setBackgroundTintList(ColorStateList.valueOf(uiColor("text.accent")));e.setSaveEnabled(false);e.setSaveFromParentEnabled(false);e.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);parent.addView(e,new LinearLayout.LayoutParams(-1,-2));return e;}
    private void confirm(String title,String message,boolean destructive,Runnable action){AlertDialog d=new AlertDialog.Builder(requireContext()).setTitle(title).setMessage(message).setNegativeButton("取消",null).setPositiveButton("确认",(x,w)->{if(started&&!busy)action.run();else toast("同步进行中或页面已关闭，请稍后重试");}).create();showDialog(d,destructive);}
    private void showMessage(String title,String message){if(!started||!isAdded())return;showDialog(new AlertDialog.Builder(requireContext()).setTitle(title).setMessage(message).setPositiveButton("确定",null).create(),false);}
    private ArrayAdapter<String> adapter(String[] values){return new ArrayAdapter<String>(requireContext(),android.R.layout.simple_list_item_1,values){public View getView(int p,View convert,ViewGroup parent){TextView t=(TextView)super.getView(p,convert,parent);t.setTextColor(uiColor("dialog.text"));return t;}};}
    private void showDialog(AlertDialog d,boolean destructive){if(!started||!isAdded())return;dialogs.add(d);d.setOnDismissListener(x->dialogs.remove(d));d.show();Window w=d.getWindow();if(w!=null)w.setBackgroundDrawable(uiDrawable("dialog.background",theme.number("dialog.cornerRadius",28)));TextView m=d.findViewById(android.R.id.message);if(m!=null)m.setTextColor(uiColor("dialog.text"));int id=getResources().getIdentifier("alertTitle","id","android");TextView t=id==0?null:d.findViewById(id);if(t!=null)t.setTextColor(uiColor("dialog.text"));for(int which:new int[]{AlertDialog.BUTTON_POSITIVE,AlertDialog.BUTTON_NEGATIVE,AlertDialog.BUTTON_NEUTRAL}){Button b=d.getButton(which);if(b!=null){b.setAllCaps(false);b.setTextColor(uiColor(destructive&&which==AlertDialog.BUTTON_POSITIVE?"dialog.destructive":"dialog.button"));}}}
    private void dismissDialogs(){for(AlertDialog d:new ArrayList<>(dialogs))d.dismiss();dialogs.clear();}
    private int dp(float value){return CloudTheme.dp(requireContext(),value);}
    private void toast(String value){if(getContext()!=null&&value!=null&&!value.isEmpty())Toast.makeText(getContext(),value,Toast.LENGTH_LONG).show();}
    private static final class Farm{final String name,queue;final boolean local,known,cloud;Farm(String n,boolean l,boolean k,boolean c,String q){name=n;local=l;known=k;cloud=c;queue=q;}}
    private static final class Pending{final String op,platform,farm,account,source;Pending(String o,String p,String f,String a,String s){op=o;platform=p;farm=f;account=a;source=s;}}
}
