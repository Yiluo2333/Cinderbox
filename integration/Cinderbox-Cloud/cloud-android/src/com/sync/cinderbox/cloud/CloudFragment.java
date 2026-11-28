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
    private static final String LIST="list",FARM="farm",LOGIN="login",MORE="more",DIAGNOSTICS="diagnostics",BACKUPS="backups";
    private static final String LOGIN_CHOOSE="choose",LOGIN_QR="qr",LOGIN_APPROVE="approve",LOGIN_GUARD="guard";
    private static final AtomicLong IDS=new AtomicLong(System.currentTimeMillis());
    private String screen=LIST,platform="desktop",selectedFarm="",loginMethod=LOGIN_CHOOSE;
    private String account="unbound",steamId="",boundAccount="unbound";
    private String note="正在连接云进程…",queue="",scheduler="尚未确认",guardKind="",guardDetail="",lastResult="",listMessage="正在读取标准存档…";
    private boolean authenticated,busy,cloudKnown,listLoaded,listLoading,started,boundRequested,connected,qrWanted;
    private int lifecycleToken;
    private long lastListAt;
    private final LinkedHashMap<String,Farm> farms=new LinkedHashMap<>();
    private final ArrayList<String> backups=new ArrayList<>();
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
    private LinearLayout page,farmList,guardCard,guardCodeControls;
    private TextView statusText,accountTitle,accountDetails,queueText,scheduleText,listSummary,loginStatus,guardStatus;
    private Button accountAction,refreshButton,guardCodeSwitch,guardApprove;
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
            Bundle saved=state.getBundle("scroll");if(saved!=null)for(String key:saved.keySet())positions.put(key,saved.getInt(key));}
    }
    @Override public View onCreateView(LayoutInflater inflater,ViewGroup container,Bundle state){
        theme=CloudTheme.get(requireActivity());frame=new FrameLayout(requireContext());frame.setBackground(theme.drawable(requireContext(),"app.background",0));
        frame.setOnApplyWindowInsetsListener((view,insets)->{view.post(this::applyHostInsets);return insets;});
        frame.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob)->applyHostInsets());frame.getViewTreeObserver().addOnGlobalLayoutListener(hostLayout);
        render();frame.post(()->{if(frame!=null){frame.requestApplyInsets();applyHostInsets();}});return frame;
    }
    @Override public void onStart(){
        super.onStart();started=true;final int token=++lifecycleToken;
        reply=new Messenger(new Handler(Looper.getMainLooper(),m->{if(started&&token==lifecycleToken&&frame!=null)receive(m.getData(),m.what==CloudIpc.EVENT);return true;}));
        bindingContext=requireContext().getApplicationContext();
        try{boundRequested=bindingContext.bindService(new Intent(bindingContext,CloudService.class),connection,Context.BIND_AUTO_CREATE);}catch(RuntimeException e){boundRequested=false;}
        if(!boundRequested){note="云进程尚未连接，请重新打开存档页";updateStatus();}
    }
    @Override public void onStop(){
        saveScroll();clearSensitive();dismissDialogs();
        if(connected&&service!=null&&reply!=null){Bundle b=base();b.putLong("requestId",IDS.incrementAndGet());try{service.send(CloudIpc.request("unsubscribe",b,reply));}catch(RemoteException ignored){}}
        started=false;++lifecycleToken;pending.clear();latest.clear();listLoading=false;
        if(boundRequested&&bindingContext!=null)try{bindingContext.unbindService(connection);}catch(IllegalArgumentException ignored){}
        boundRequested=false;connected=false;service=null;reply=null;bindingContext=null;super.onStop();
    }
    @Override public void onDestroyView(){saveScroll();clearSensitive();dismissDialogs();if(frame!=null&&frame.getViewTreeObserver().isAlive())frame.getViewTreeObserver().removeOnGlobalLayoutListener(hostLayout);clearViews();frame=null;theme=null;super.onDestroyView();}
    @Override public void onSaveInstanceState(Bundle state){
        saveScroll();state.putString("screen",screen);state.putString("platform",platform);state.putString("farm",selectedFarm);state.putString("loginMethod",loginMethod);Bundle saved=new Bundle();
        for(Map.Entry<String,Integer> e:positions.entrySet())saved.putInt(e.getKey(),e.getValue());state.putBundle("scroll",saved);super.onSaveInstanceState(state);
    }
    /** The host calls this before its normal Back handling. */
    public boolean handleBack(){if(LIST.equals(screen))return false;if(LOGIN.equals(screen)&&!LOGIN_CHOOSE.equals(loginMethod))selectLoginMethod(LOGIN_CHOOSE);else navigate(LIST);return true;}

    private final ServiceConnection connection=new ServiceConnection(){
        public void onServiceConnected(ComponentName n,IBinder binder){if(!started)return;service=new Messenger(binder);connected=true;send("subscribe",base(),false);refreshList();updateStatus();}
        public void onServiceDisconnected(ComponentName n){connected=false;service=null;listLoading=false;pending.clear();latest.clear();note="云进程连接已断开，请重新打开存档页";updateStatus();}
        public void onBindingDied(ComponentName n){onServiceDisconnected(n);}
        public void onNullBinding(ComponentName n){onServiceDisconnected(n);}
    };
    private static boolean validScreen(String s){return LIST.equals(s)||FARM.equals(s)||LOGIN.equals(s)||MORE.equals(s)||DIAGNOSTICS.equals(s)||BACKUPS.equals(s);}
    private static String normalize(String s){return "mobile".equals(s)?"mobile":"desktop";}
    private String platformName(){return "mobile".equals(platform)?"手机版":"桌面版";}
    private String positionKey(){return screen+":"+platform+":"+(FARM.equals(screen)||BACKUPS.equals(screen)?selectedFarm:LOGIN.equals(screen)?loginMethod:"");}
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
        page=new LinearLayout(requireContext());page.setOrientation(1);page.setPadding(dp(16),dp(8),dp(16),dp(24));scroll.addView(page,new ScrollView.LayoutParams(-1,-2));frame.addView(scroll,new FrameLayout.LayoutParams(-1,-1));
        if(LIST.equals(screen))renderList();else if(FARM.equals(screen))renderFarm();else if(LOGIN.equals(screen))renderLogin();else if(MORE.equals(screen))renderMore();else if(DIAGNOSTICS.equals(screen))renderDiagnostics();else renderBackups();
        updateStatus();final int y=positions.containsKey(positionKey())?positions.get(positionKey()):0;final ScrollView target=scroll;target.post(()->{if(scroll==target)target.scrollTo(0,y);});
    }
    private void clearViews(){guarded.clear();scroll=null;page=null;farmList=null;guardCard=null;guardCodeControls=null;statusText=null;accountTitle=null;accountDetails=null;queueText=null;scheduleText=null;listSummary=null;loginStatus=null;guardStatus=null;accountAction=null;refreshButton=null;guardCodeSwitch=null;guardApprove=null;username=null;password=null;guard=null;qrImage=null;}

    private void renderList(){
        LinearLayout heading=new LinearLayout(requireContext());heading.setGravity(Gravity.CENTER_VERTICAL);heading.addView(label("存档",28,"text.primary",true),new LinearLayout.LayoutParams(0,-2,1));heading.addView(textButton("更多",v->navigate(MORE)),new LinearLayout.LayoutParams(-2,-2));page.addView(heading);
        LinearLayout c=card(page),accountRow=new LinearLayout(requireContext());accountRow.setGravity(Gravity.CENTER_VERTICAL);
        accountTitle=label("",16,"card.text",true);accountTitle.setSingleLine(true);accountTitle.setEllipsize(android.text.TextUtils.TruncateAt.END);
        accountRow.addView(accountTitle,new LinearLayout.LayoutParams(0,-2,1));accountAction=button("登录 Steam",v->{if(authenticated)navigate(MORE);else openLogin();},false);accountAction.setMinHeight(dp(40));accountAction.setMinimumHeight(dp(40));accountAction.setPadding(dp(16),dp(6),dp(16),dp(6));accountRow.addView(accountAction,new LinearLayout.LayoutParams(-2,-2));c.addView(accountRow);
        statusText=text(c,"",12,"card.textSecondary");statusText.setSingleLine(true);statusText.setEllipsize(android.text.TextUtils.TruncateAt.END);
        LinearLayout toolbar=new LinearLayout(requireContext());toolbar.setGravity(Gravity.CENTER_VERTICAL);Button selector=textButton(platformName()+" ▾",v->choosePlatform());selector.setContentDescription("选择存档平台，当前"+platformName());
        toolbar.addView(selector,new LinearLayout.LayoutParams(0,-2,1));refreshButton=textButton("刷新",v->refreshList());toolbar.addView(refreshButton,new LinearLayout.LayoutParams(-2,-2));page.addView(toolbar);
        text(page,"我的存档",20,"text.primary",true);listSummary=text(page,"",12,"text.secondary");farmList=new LinearLayout(requireContext());farmList.setOrientation(1);page.addView(farmList);renderRows();
        text(page,"仅同步标准存档，QuickSave 不参与。打开与刷新只读取列表；同步、下载及版本选择在农场详情中执行。",12,"text.secondary");
    }
    private void renderRows(){
        if(farmList==null)return;farmList.removeAllViews();
        if(farms.isEmpty()){LinearLayout c=card(farmList);text(c,listLoading?"正在读取存档…":"暂无标准存档",16,"card.text",true);text(c,listLoading?"正在检查本地目录与可用云端列表。":"可在“更多”导入本平台原存档，或登录并绑定 Steam 账号后刷新云端列表。",14,"card.textSecondary");return;}
        for(Farm f:farms.values()){LinearLayout c=card(farmList);text(c,farmName(f.name),16,"card.text",true);String q=queueLabel(f.queue);text(c,presence(f)+(q.isEmpty()?"":" · "+q),14,"CONFLICT".equals(f.queue)?"status.warning":"card.textSecondary");
            c.setClickable(true);c.setFocusable(true);c.setContentDescription(farmName(f.name)+"，"+presence(f)+(q.isEmpty()?"":"，"+q)+"，查看详情");c.setOnClickListener(v->{selectedFarm=f.name;navigate(FARM);});}
    }
    private void renderFarm(){
        subheading("农场详情");Farm f=farms.get(selectedFarm);LinearLayout c=card(page);text(c,farmName(selectedFarm),22,"card.text",true);text(c,selectedFarm,12,"card.textSecondary");text(c,platformName()+" · "+(f==null?"列表待刷新":presence(f)),14,"card.textSecondary");
        if(f!=null&&!queueLabel(f.queue).isEmpty())text(c,queueLabel(f.queue),14,"CONFLICT".equals(f.queue)?"status.warning":"card.textSecondary");text(c,"仅比较标准存档文件，不按游戏天数自动选择版本。",12,"card.textSecondary");
        page.addView(button("同步此农场",v->sync("ABORT"),true));page.addView(textButton("选择冲突版本",v->conflict()));
        page.addView(textButton("备份与恢复",v->{backups.clear();navigate(BACKUPS);Bundle b=base();b.putString("farm",selectedFarm);send("backups",b,true);}));
        statusText=text(page,lastResult,14,"text.secondary");text(page,"下载或恢复前会备份被替换的一侧。游戏运行时禁止下载与恢复。",12,"text.secondary");
    }
    private void renderLogin(){
        page.addView(textButton(LOGIN_CHOOSE.equals(loginMethod)?"返回存档":"返回登录方式",v->handleBack()));text(page,LOGIN_CHOOSE.equals(loginMethod)?"登录 Steam":loginMethodTitle(),24,"text.primary",true);
        text(page,"认证信息只发送到本机云进程。页面关闭或切换方式后清空密码、验证码与二维码。",12,"text.secondary");LinearLayout c=card(page);loginStatus=text(c,note,14,"card.text");
        if(LOGIN_CHOOSE.equals(loginMethod)){
            text(c,"选择登录方式",20,"card.text",true);
            c.addView(cardTextButton("二维码",v->selectLoginMethod(LOGIN_QR)));text(c,"进入后手动生成二维码，使用 Steam 手机应用扫码。",12,"card.textSecondary");
            c.addView(cardTextButton("账号密码 + Approve",v->selectLoginMethod(LOGIN_APPROVE)));text(c,"输入账号密码后，在 Steam 手机应用批准登录。",12,"card.textSecondary");
            c.addView(cardTextButton("账号密码 + Guard",v->selectLoginMethod(LOGIN_GUARD)));text(c,"输入账号密码后，提交 Steam Guard 或邮箱验证码。",12,"card.textSecondary");
            return;
        }
        if(LOGIN_QR.equals(loginMethod)){text(c,"使用 Steam 手机应用扫码",20,"card.text",true);qrImage=new ImageView(requireContext());qrImage.setAdjustViewBounds(true);qrImage.setScaleType(ImageView.ScaleType.FIT_CENTER);qrImage.setSaveEnabled(false);qrImage.setContentDescription("Steam 登录二维码，仅在本页显示");qrImage.setVisibility(View.GONE);
            LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(dp(224),dp(224));p.gravity=Gravity.CENTER_HORIZONTAL;p.topMargin=dp(12);p.bottomMargin=dp(12);c.addView(qrImage,p);
            c.addView(button("生成 / 刷新二维码",v->startQrLogin(),true));
        }else{text(c,loginMethodTitle(),20,"card.text",true);text(c,LOGIN_APPROVE.equals(loginMethod)?"点击登录后，请在 Steam 手机应用批准本次登录；批准后会自动继续。":"点击登录后，请输入 Steam 要求的 Guard 或邮箱验证码。",14,"card.textSecondary");
            username=edit(c,"Steam 账号",InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);password=edit(c,"Steam 密码",InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
            c.addView(button("登录",v->startPasswordLogin(),true));
            LinearLayout g=guardCard=card(page);text(g,"Steam 登录验证",16,"card.text",true);guardStatus=text(g,guardPrompt(),14,"card.textSecondary");
            guardCodeControls=new LinearLayout(requireContext());guardCodeControls.setOrientation(1);g.addView(guardCodeControls,new LinearLayout.LayoutParams(-1,-2));guard=edit(guardCodeControls,"Steam Guard 验证码",InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS);guardCodeControls.addView(button("提交验证码",v->submitGuardCode(),true));
            g.addView(guardApprove=cardTextButton("已在 Steam 应用确认",v->confirmMobileApproval()));guarded.add(guardApprove);
            g.addView(guardCodeSwitch=cardTextButton("改用 Steam Guard 验证码",v->switchToGuardCode()));guarded.add(guardCodeSwitch);
        }
        text(page,"登录完成后，请在“更多”确认账号绑定与本地存档归属。",12,"text.secondary");updateGuardViews();
    }
    private void renderMore(){
        subheading("更多设置");text(page,"当前平台："+platformName()+"。每项操作会说明实际范围。",14,"text.secondary");
        LinearLayout a=card(page);text(a,"账号与归属",20,"card.text",true);accountTitle=text(a,"",16,"card.text");accountDetails=text(a,"",12,"card.textSecondary");a.addView(cardTextButton(authenticated?"Steam 登录与验证":"登录 Steam",v->openLogin()));a.addView(button("绑定当前 Steam 账号",v->confirmBind(),true));a.addView(cardTextButton("确认本平台全部本地存档归属",v->confirmClaim()));
        LinearLayout c=card(page);text(c,"导入与同步",20,"card.text",true);c.addView(cardTextButton("导入本平台原存档",v->confirmImport()));c.addView(cardTextButton("检查并同步本平台全部农场",v->confirmPreflight()));c.addView(cardTextButton("归属全部未绑定离线快照",v->confirmAdopt()));
        LinearLayout r=card(page);text(r,"重试与诊断",20,"card.text",true);r.addView(cardTextButton("重试当前账号待同步任务",v->confirmRetry()));r.addView(cardTextButton("重试后台调度",v->send("scheduleRetry",base(),true)));r.addView(cardTextButton("诊断信息",v->{navigate(DIAGNOSTICS);send("status",base(),true);}));
        Button logout=textButton("退出 Steam 登录",v->confirm("退出 Steam 登录","退出当前认证会话。绑定账号、本地备份、基线和待同步任务保留在原账号下。",true,()->send("logout",base(),true)));logout.setTextColor(theme.color("dialog.destructive"));page.addView(logout);statusText=text(page,"",12,"text.secondary");
    }
    private void renderDiagnostics(){
        subheading("诊断信息");LinearLayout c=card(page);text(c,"连接与账号",20,"card.text",true);accountTitle=text(c,"",16,"card.text");accountDetails=text(c,"",14,"card.textSecondary");statusText=text(c,"",14,"card.textSecondary");text(c,"待同步任务",16,"card.text",true);queueText=text(c,"",14,"card.textSecondary");text(c,"后台调度",16,"card.text",true);scheduleText=text(c,"",14,"card.textSecondary");
        page.addView(textButton("刷新诊断",v->send("status",base(),true)));text(page,"调度请求获系统接受不代表任务已执行，仍受网络和系统后台策略限制。此页不显示二维码、密码、验证码或令牌。",12,"text.secondary");
    }
    private void renderBackups(){
        subheading("备份与恢复");text(page,farmName(selectedFarm)+" · "+platformName(),16,"text.primary",true);text(page,"只显示当前绑定账号、当前平台、此农场的本地备份。",12,"text.secondary");
        if(backups.isEmpty()){LinearLayout c=card(page);text(c,"暂无可恢复备份，或正在读取…",14,"card.textSecondary");}else for(String id:backups){LinearLayout c=card(page);text(c,id,14,"card.text",true);c.addView(cardTextButton("恢复此备份",v->confirmRestore(id)));}
        page.addView(textButton("刷新备份",v->{Bundle b=base();b.putString("farm",selectedFarm);send("backups",b,true);}));statusText=text(page,lastResult,12,"text.secondary");
    }
    private void subheading(String title){page.addView(textButton("返回存档",v->navigate(LIST)));text(page,title,24,"text.primary",true);}
    private void openLogin(){loginMethod=LOGIN_CHOOSE;navigate(LOGIN);}
    private static boolean validLoginMethod(String method){return LOGIN_CHOOSE.equals(method)||LOGIN_QR.equals(method)||LOGIN_APPROVE.equals(method)||LOGIN_GUARD.equals(method);}
    private boolean isCredentialMethod(){return LOGIN_APPROVE.equals(loginMethod)||LOGIN_GUARD.equals(loginMethod);}
    private String loginMethodTitle(){return LOGIN_QR.equals(loginMethod)?"二维码":LOGIN_APPROVE.equals(loginMethod)?"账号密码 + Approve":LOGIN_GUARD.equals(loginMethod)?"账号密码 + Guard":"选择登录方式";}
    private void selectLoginMethod(String method){if(!validLoginMethod(method))return;saveScroll();clearSensitive();loginMethod=method;render();}
    private void startQrLogin(){if(!LOGIN_QR.equals(loginMethod))return;Bundle b=base();b.putBoolean("refresh",true);send("qr",b,true);}
    private void startPasswordLogin(){
        if(!isCredentialMethod())return;String name=username==null?"":username.getText().toString().trim(),secret=password==null?"":password.getText().toString();if(name.isEmpty()||secret.isEmpty()){toast("请输入账号与密码");return;}
        Bundle b=base();b.putString("username",name);b.putString("password",secret);b.putString("loginMethod",loginMethod);password.setText("");
        if(send("login",b,true)){guardKind="";guardDetail="";}b.remove("password");b.remove("username");updateGuardViews();
    }
    private void submitGuardCode(){if(!LOGIN_GUARD.equals(loginMethod)||!isCodeChallenge())return;String code=guard==null?"":guard.getText().toString().trim();if(code.isEmpty()){toast("请输入验证码");return;}Bundle b=base();b.putString("code",code);guard.setText("");send("guard",b,true);b.remove("code");}
    private void confirmMobileApproval(){if(!LOGIN_APPROVE.equals(loginMethod)||!"DEVICE_CONFIRMATION".equals(guardKind))return;Bundle b=base();b.putBoolean("useCode",false);send("approve",b,true);}
    private void switchToGuardCode(){if(!LOGIN_APPROVE.equals(loginMethod)||!canUseGuardCode())return;Bundle b=base();b.putBoolean("useCode",true);if(send("approve",b,true))selectLoginMethod(LOGIN_GUARD);}
    private boolean isCodeChallenge(){return "DEVICE_CODE".equals(guardKind)||"EMAIL_CODE".equals(guardKind);}
    private void updateGuardViews(){
        boolean approval=LOGIN_APPROVE.equals(loginMethod)&&"DEVICE_CONFIRMATION".equals(guardKind),code=LOGIN_GUARD.equals(loginMethod)&&isCodeChallenge();
        if(guardCard!=null)guardCard.setVisibility(approval||code?View.VISIBLE:View.GONE);if(guardCodeControls!=null)guardCodeControls.setVisibility(code?View.VISIBLE:View.GONE);
        if(guardApprove!=null)guardApprove.setVisibility(approval?View.VISIBLE:View.GONE);if(guardCodeSwitch!=null)guardCodeSwitch.setVisibility(approval&&canUseGuardCode()?View.VISIBLE:View.GONE);if(guardStatus!=null)guardStatus.setText(guardPrompt());
    }
    private void choosePlatform(){AlertDialog d=new AlertDialog.Builder(requireContext()).setTitle("选择存档平台").setAdapter(adapter(new String[]{"桌面版（desktop）","手机版（mobile）"}),(dialog,which)->{String p=which==1?"mobile":"desktop";if(p.equals(platform))return;saveScroll();platform=p;selectedFarm="";invalidate();pending.clear();latest.clear();screen=LIST;render();refreshList();}).setNegativeButton("取消",null).create();showDialog(d,false);}

    private void confirmBind(){
        if(!authenticated||steamId.isEmpty()){toast("请先完成 Steam 登录");return;}final String id=steamId;
        confirm("绑定 Steam 账号","将应用在 desktop 与 mobile 两个平台的后续同步绑定至 SteamID "+id+"。其他账号的备份、基线和任务不会转移；内容不同仍需选择版本。",false,()->{if(!authenticated||!id.equals(steamId)){toast("账号已变化，请重新确认");return;}Bundle b=base();b.putString("steamId",id);send("bind",b,true);});
    }
    private void confirmClaim(){
        if(!requireAccount())return;final String id=steamId,p=platform;confirm("确认本平台全部本地存档归属","范围："+p+"/SavesCloud 中当前全部农场，不仅是选中的农场。确认它们全部属于 SteamID "+id+"？其他平台、历史快照和旧账号任务不会转移，此操作本身不会上传。",false,()->{if(!sameIdentity(id,p))return;Bundle b=base();b.putString("steamId",id);send("claim",b,true);});
    }
    private void confirmImport(){final String p=platform;confirm("导入本平台全部原存档","范围："+p+"/Saves 中全部符合要求的农场标准文件，复制到同平台 SavesCloud；已有新版农场跳过，原文件不修改，QuickSave 排除。这是本平台批量导入，不仅是选中农场。",false,()->{if(p.equals(platform))send("import",base(),true);});}
    private void confirmPreflight(){final String p=platform;confirm("检查并同步本平台全部农场","范围："+p+" 平台全部本地及云端农场。会执行比较、上传或下载；冲突时停止该农场并要求选择。游戏运行时禁止下载。",false,()->{if(p.equals(platform))send("preflight",base(),true);});}
    private void confirmAdopt(){
        if(!requireAccount())return;final String id=steamId;confirm("归属全部未绑定离线快照","范围：desktop 与 mobile 两个平台、全部农场、所有未绑定离线快照，不受当前平台或农场选择限制。仅当它们全部属于 SteamID "+id+" 时继续；混有其他账号内容时请取消。确认后进入此账号待同步队列，冲突仍由你选择。",false,()->{if(!authenticated||!id.equals(steamId)){toast("账号已变化，请重新确认");return;}send("adopt",base(),true);});
    }
    private void confirmRetry(){confirm("重试当前账号待同步任务","范围：当前绑定账号在 desktop 与 mobile 两个平台全部农场的待处理或失败快照，不受当前平台与农场选择限制。冲突任务仍需在农场详情选择版本。",false,()->send("retry",base(),true));}
    private void confirmRestore(String id){final String p=platform,f=selectedFarm,a=account;confirm("恢复此农场本地备份","范围："+p+" / "+f+"，备份 "+id+"。当前本地版本会先备份。恢复后不会立即覆盖云端，下次同步重新比较。",true,()->{if(!p.equals(platform)||!f.equals(selectedFarm)||!a.equals(account)){toast("存档范围已变化，请重新选择");return;}Bundle b=base();b.putString("farm",f);b.putString("backupId",id);send("restore",b,true);});}
    private boolean requireAccount(){if(!authenticated||steamId.isEmpty()||!steamId.equals(boundAccount)){toast("请先登录并绑定当前 Steam 账号");return false;}return true;}
    private boolean sameIdentity(String id,String p){if(!authenticated||!id.equals(steamId)||!p.equals(platform)){toast("账号或平台已变化，请重新确认");return false;}return true;}
    private void conflict(){
        if(selectedFarm.isEmpty())return;final String f=selectedFarm,p=platform;AlertDialog d=new AlertDialog.Builder(requireContext()).setTitle("选择此农场冲突版本").setMessage(p+" / "+f+"。操作前会备份被替换的一侧，并再次核对云端。请根据实际存档内容选择，不要只比较游戏天数。")
            .setNegativeButton("取消",null).setNeutralButton("保留本地",(x,w)->confirm("用本地替换此农场云端版本",p+" / "+f+"：上传本地标准存档，替换此农场云端版本。其他农场不变。",true,()->{if(f.equals(selectedFarm)&&p.equals(platform))sync("LOCAL_WINS");}))
            .setPositiveButton("保留云端",(x,w)->confirm("用云端替换此农场本地版本",p+" / "+f+"：下载云端标准存档，替换此农场 SavesCloud 中的本地版本。其他农场不变。",true,()->{if(f.equals(selectedFarm)&&p.equals(platform))sync("REMOTE_WINS");})).create();showDialog(d,false);
    }
    private void sync(String policy){if(selectedFarm.isEmpty()){toast("请先选择农场");return;}Bundle b=base();b.putString("farm",selectedFarm);b.putString("policy",policy);send("sync",b,true);}

    private Bundle base(){Bundle b=new Bundle();b.putString("platform",platform);return b;}
    private boolean send(String op,Bundle values,boolean tracked){
        if(!started||!connected||service==null||reply==null){if(!"subscribe".equals(op))toast("云进程尚未连接");return false;}Bundle b=new Bundle(values);long id=IDS.incrementAndGet();b.putLong("requestId",id);b.putString("platform",platform);
        if(!"subscribe".equals(op)&&!account.isEmpty())b.putString("expectedAccount",account);
        if(tracked){pending.put(id,new Pending(op,platform,b.getString("farm",""),account));latest.put(op,id);}
        try{if("qr".equals(op))qrWanted=true;service.send(CloudIpc.request(op,b,reply));return true;}catch(RemoteException e){if("qr".equals(op))qrWanted=false;pending.remove(id);connected=false;note="云进程连接中断";listLoading=false;updateStatus();toast(note);return false;}
    }
    private void refreshList(){if(!connected)return;listLoading=true;listMessage="正在读取标准存档…";if(!send("list",base(),true))listLoading=false;if(LIST.equals(screen)){renderRows();updateStatus();}}
    private void invalidate(){farms.clear();backups.clear();listLoaded=false;cloudKnown=false;listLoading=false;lastListAt=0;listMessage="账号或平台已变化，请刷新列表";}
    private void receive(Bundle b,boolean event){
        String op=b.getString("op","");if(event){if("status".equals(op))receiveStatus(b);return;}long id=b.getLong("requestId",Long.MIN_VALUE);Pending p=pending.remove(id);
        if(p==null||!p.op.equals(op)||!Long.valueOf(id).equals(latest.get(op))||!p.platform.equals(platform)||!p.platform.equals(b.getString("platform",""))||!p.farm.equals(b.getString("farm","")))return;
        if(!"bind".equals(op)&&!p.account.equals(b.getString("account","unbound"))){if("list".equals(op))listLoading=false;send("subscribe",base(),false);return;}if(!p.farm.isEmpty()&&!p.farm.equals(selectedFarm))return;
        String status=b.getString("status",""),message=b.getString("message","");lastResult=message;if("status".equals(op)){receiveStatus(b);return;}
        if("list".equals(op)){listLoading=false;listLoaded=!"ERROR".equals(status);listMessage=message;lastListAt=System.currentTimeMillis();cloudKnown=b.getBoolean("cloudKnown",false);farms.clear();ArrayList<Bundle> details=b.getParcelableArrayList("farmDetails");
            if(details!=null)for(Bundle d:details){String name=d.getString("farm","");if(!name.isEmpty())farms.put(name,new Farm(name,d.getBoolean("localPresent"),d.getBoolean("cloudKnown",cloudKnown),d.getBoolean("cloudPresent"),d.getString("queueState","")));}
            ArrayList<String> names=b.getStringArrayList("farms");if(names!=null)for(String n:names)if(!farms.containsKey(n))farms.put(n,new Farm(n,false,false,false,""));
            if(LIST.equals(screen)||FARM.equals(screen)){saveScroll();render();}if("ERROR".equals(status))toast(message);return;}
        if("backups".equals(op)){backups.clear();ArrayList<String> items=b.getStringArrayList("backups");if(items!=null)backups.addAll(items);if(BACKUPS.equals(screen)){saveScroll();render();}}
        if("ERROR".equals(status)||"CONFLICT".equals(status)||"BIND_REQUIRED".equals(status))showMessage("CONFLICT".equals(status)?"需要选择存档版本":"存档操作结果",message);else if(!message.isEmpty())toast(message);
        if(!"login".equals(op)&&!"qr".equals(op)&&!"guard".equals(op)&&!"approve".equals(op)&&!"backups".equals(op)&&!"scheduleRetry".equals(op))refreshList();updateStatus();
    }
    private void receiveStatus(Bundle b){
        if(!"OK".equals(b.getString("status","OK"))){note=b.getString("message",note);updateStatus();return;}
        String next=b.getString("account",b.getString("boundAccount","unbound")),nextSteam=b.getString("steamId","");boolean nextAuth=b.getBoolean("authenticated",false);boolean changed=!account.equals(next)||!steamId.equals(nextSteam)||authenticated!=nextAuth;String oldQueue=queue;
        account=next;steamId=nextSteam;authenticated=nextAuth;boundAccount=b.getString("boundAccount",account);busy=b.getBoolean("busy",false);note=b.getString("message",note);queue=b.getString("queue","");scheduler=b.getString("scheduler","尚未确认");
        if(changed){saveScroll();clearSensitive();guardKind="";guardDetail="";pending.clear();latest.clear();invalidate();dismissDialogs();if(authenticated&&LOGIN.equals(screen))screen=LIST;if(!LOGIN.equals(screen))render();if(connected)refreshList();}
        else if(!oldQueue.equals(queue)&&connected&&!listLoading)refreshList();
        if(b.containsKey("guard")){guardKind=b.getString("guard","");guardDetail=b.getString("guardDetail","");}
        if(b.containsKey("qr")&&qrWanted&&LOGIN.equals(screen)&&LOGIN_QR.equals(loginMethod)&&!authenticated)showQr(b.getString("qr",""));updateStatus();
    }
    private void updateStatus(){
        if(frame==null||theme==null)return;if(accountTitle!=null)accountTitle.setText((authenticated?"Steam 已登录":"Steam 未登录")+(LIST.equals(screen)?(authenticated?(steamId.equals(boundAccount)?" · 已绑定":" · 待绑定"):("unbound".equals(boundAccount)?" · 未绑定":" · 已保留绑定")):""));
        if(accountDetails!=null)accountDetails.setText((authenticated?"SteamID "+steamId:"可先查看本地标准存档")+"\n绑定账号："+("unbound".equals(boundAccount)?"尚未绑定":boundAccount));
        String visibleNote=LIST.equals(screen)&&note.matches("已登录 .+，SteamID [1-9][0-9]{14,19}")?"Steam 已连接":note;
        if(accountAction!=null)accountAction.setText(authenticated?"账号设置":"登录 Steam");if(statusText!=null)statusText.setText(visibleNote+(busy?"\n正在同步，请勿切换账号或启动下载":""));if(loginStatus!=null)loginStatus.setText(note);updateGuardViews();
        if(queueText!=null)queueText.setText(queue.isEmpty()?"当前没有已记录的待处理快照":queue);if(scheduleText!=null)scheduleText.setText(scheduler);
        if(listSummary!=null){String time=lastListAt==0?"":" · 列表更新 "+DateFormat.getTimeInstance(DateFormat.SHORT).format(new Date(lastListAt));listSummary.setText((listLoading?"正在刷新…":listLoaded?(cloudKnown?"已读取本地与云端状态":"仅确认本地状态，云端状态未知"):listMessage)+time);}
        if(refreshButton!=null)refreshButton.setEnabled(connected&&!listLoading);for(Button b:guarded){b.setEnabled(connected&&!busy);b.setAlpha(connected&&!busy?1f:theme.number("disabled",.4f));}
    }
    private boolean canUseGuardCode(){return "DEVICE_CONFIRMATION".equals(guardKind)&&"canUseCode=true".equals(guardDetail);}
    private String guardPrompt(){
        if("DEVICE_CONFIRMATION".equals(guardKind))return "请在 Steam 手机应用确认本次登录。确认后会自动继续，无需再次点击确认按钮。"+(canUseGuardCode()?"也可选择下方“改用 Steam Guard 验证码”。":"");
        if("DEVICE_CODE".equals(guardKind)||"EMAIL_CODE".equals(guardKind))return ("previousCodeWasIncorrect=true".equals(guardDetail)?"上次验证码不正确，请重新输入。":"")+("DEVICE_CODE".equals(guardKind)?"请输入 Steam 手机应用中的 Steam Guard 验证码。":"请输入 Steam 发送到邮箱的验证码。");
        return "如 Steam 要求验证码，请在下方提交；手机应用确认成功后会自动继续登录。";
    }
    private static String farmName(String s){int p=s.lastIndexOf('_');return p>0?s.substring(0,p):s.isEmpty()?"未选择农场":s;}
    private static String presence(Farm f){return(f.local?"本地已有":"本地未发现")+" · "+(!f.known?"云端状态未知":f.cloud?"云端已有":"云端未发现");}
    private static String queueLabel(String s){if("CONFLICT".equals(s))return"需要选择版本";if("ERROR".equals(s))return"同步失败，任务已保留";if("PENDING".equals(s))return"等待同步";if("UNBOUND".equals(s))return"离线快照尚未确认归属";if("STALE".equals(s))return"历史快照已保留，需从当前存档重新比较";if("DONE".equals(s))return"已记录的快照任务已完成";return"";}

    private void showQr(String url){
        clearQr();if(qrImage==null)return;if(url==null||url.trim().isEmpty()){if(loginStatus!=null)loginStatus.setText("正在等待 Steam 提供登录二维码…");return;}
        try{int size=512;BitMatrix m=new QRCodeWriter().encode(url,BarcodeFormat.QR_CODE,size,size);int[] pixels=new int[size*size];for(int y=0;y<size;y++)for(int x=0;x<size;x++)pixels[y*size+x]=m.get(x,y)?0xff000000:0xffffffff;qrBitmap=Bitmap.createBitmap(pixels,size,size,Bitmap.Config.ARGB_8888);qrImage.setImageBitmap(qrBitmap);qrImage.setVisibility(View.VISIBLE);if(loginStatus!=null)loginStatus.setText("用 Steam 手机应用扫码，并在手机上确认登录");}catch(Exception e){if(loginStatus!=null)loginStatus.setText("二维码渲染失败，请刷新或改用账号密码登录");}
    }
    private void clearQr(){if(qrImage!=null){qrImage.setImageDrawable(null);qrImage.setVisibility(View.GONE);}if(qrBitmap!=null){qrBitmap.recycle();qrBitmap=null;}}
    private void clearSensitive(){qrWanted=false;if(username!=null)username.setText("");if(password!=null)password.setText("");if(guard!=null)guard.setText("");clearQr();}
    private TextView label(String value,float size,String role,boolean bold){TextView t=new TextView(requireContext());t.setText(value);t.setTextSize(size);t.setTextColor(theme.color(role));t.setTypeface(Typeface.create(bold?"sans-serif-medium":"sans-serif",bold?Typeface.BOLD:Typeface.NORMAL));return t;}
    private TextView text(LinearLayout parent,String value,float size,String role){return text(parent,value,size,role,false);}
    private TextView text(LinearLayout parent,String value,float size,String role,boolean bold){TextView t=label(value,size,role,bold);t.setPadding(0,dp(4),0,dp(4));parent.addView(t,new LinearLayout.LayoutParams(-1,-2));return t;}
    private LinearLayout card(LinearLayout parent){LinearLayout c=new LinearLayout(requireContext());c.setOrientation(1);c.setPadding(dp(16),dp(12),dp(16),dp(12));Drawable bg=theme.drawable(requireContext(),"card.background",theme.number("card.cornerRadius",12));if(bg instanceof GradientDrawable)((GradientDrawable)bg).setStroke(dp(theme.number("card.strokeWidth",2)),theme.color("card.stroke"));c.setBackground(bg);c.setElevation(dp(theme.number("card.elevation",0)));LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);p.topMargin=dp(8);p.bottomMargin=dp(8);parent.addView(c,p);return c;}
    private Button button(String title,View.OnClickListener listener,boolean protect){Button b=new Button(requireContext());b.setText(title);b.setAllCaps(false);b.setTextSize(14);b.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));b.setTextColor(theme.color("button.text"));b.setBackground(theme.drawable(requireContext(),"button.background",theme.number("button.cornerRadius",28)));b.setMinHeight(dp(48));b.setMinimumHeight(dp(48));b.setPadding(dp(16),dp(10),dp(16),dp(10));b.setElevation(0);b.setOnClickListener(listener);LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);p.topMargin=dp(6);p.bottomMargin=dp(6);b.setLayoutParams(p);if(protect)guarded.add(b);return b;}
    private Button textButton(String title,View.OnClickListener listener){return textButton(title,listener,"app.icon");}
    private Button cardTextButton(String title,View.OnClickListener listener){return textButton(title,listener,"text.accent");}
    private Button textButton(String title,View.OnClickListener listener,String role){Button b=button(title,listener,false);b.setTextColor(theme.color(role));b.setBackgroundColor(android.graphics.Color.TRANSPARENT);b.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);return b;}
    private EditText edit(LinearLayout parent,String hint,int type){EditText e=new EditText(requireContext());e.setHint(hint);e.setInputType(type);e.setSingleLine();e.setTextSize(16);e.setTextColor(theme.color("card.text"));e.setHintTextColor(theme.color("card.textSecondary"));e.setBackgroundTintList(ColorStateList.valueOf(theme.color("text.accent")));e.setSaveEnabled(false);e.setSaveFromParentEnabled(false);e.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);parent.addView(e,new LinearLayout.LayoutParams(-1,-2));return e;}
    private void confirm(String title,String message,boolean destructive,Runnable action){AlertDialog d=new AlertDialog.Builder(requireContext()).setTitle(title).setMessage(message).setNegativeButton("取消",null).setPositiveButton("确认",(x,w)->{if(started&&!busy)action.run();else toast("同步进行中或页面已关闭，请稍后重试");}).create();showDialog(d,destructive);}
    private void showMessage(String title,String message){if(!started||!isAdded())return;showDialog(new AlertDialog.Builder(requireContext()).setTitle(title).setMessage(message).setPositiveButton("确定",null).create(),false);}
    private ArrayAdapter<String> adapter(String[] values){return new ArrayAdapter<String>(requireContext(),android.R.layout.simple_list_item_1,values){public View getView(int p,View convert,ViewGroup parent){TextView t=(TextView)super.getView(p,convert,parent);t.setTextColor(theme.color("dialog.text"));return t;}};}
    private void showDialog(AlertDialog d,boolean destructive){if(!started||!isAdded())return;dialogs.add(d);d.setOnDismissListener(x->dialogs.remove(d));d.show();Window w=d.getWindow();if(w!=null)w.setBackgroundDrawable(theme.drawable(requireContext(),"dialog.background",theme.number("dialog.cornerRadius",28)));TextView m=d.findViewById(android.R.id.message);if(m!=null)m.setTextColor(theme.color("dialog.text"));int id=getResources().getIdentifier("alertTitle","id","android");TextView t=id==0?null:d.findViewById(id);if(t!=null)t.setTextColor(theme.color("dialog.text"));for(int which:new int[]{AlertDialog.BUTTON_POSITIVE,AlertDialog.BUTTON_NEGATIVE,AlertDialog.BUTTON_NEUTRAL}){Button b=d.getButton(which);if(b!=null){b.setAllCaps(false);b.setTextColor(theme.color(destructive&&which==AlertDialog.BUTTON_POSITIVE?"dialog.destructive":"dialog.button"));}}}
    private void dismissDialogs(){for(AlertDialog d:new ArrayList<>(dialogs))d.dismiss();dialogs.clear();}
    private int dp(float value){return CloudTheme.dp(requireContext(),value);}
    private void toast(String value){if(getContext()!=null&&value!=null&&!value.isEmpty())Toast.makeText(getContext(),value,Toast.LENGTH_LONG).show();}
    private static final class Farm{final String name,queue;final boolean local,known,cloud;Farm(String n,boolean l,boolean k,boolean c,String q){name=n;local=l;known=k;cloud=c;queue=q;}}
    private static final class Pending{final String op,platform,farm,account;Pending(String o,String p,String f,String a){op=o;platform=p;farm=f;account=a;}}
}
