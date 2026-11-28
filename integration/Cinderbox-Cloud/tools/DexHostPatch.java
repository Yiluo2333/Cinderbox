import java.io.*;
import java.util.*;
import com.android.tools.smali.dexlib2.*;
import com.android.tools.smali.dexlib2.iface.*;
import com.android.tools.smali.dexlib2.iface.reference.MethodReference;
import com.android.tools.smali.dexlib2.immutable.*;
import com.android.tools.smali.dexlib2.immutable.reference.*;
import com.android.tools.smali.dexlib2.builder.*;
import com.android.tools.smali.dexlib2.builder.instruction.*;
import com.android.tools.smali.dexlib2.writer.pool.DexPool;
import com.android.tools.smali.dexlib2.writer.io.FileDataStore;

/** Pinned host hooks; managed initialization and existing routes remain unchanged. */
public final class DexHostPatch {
  static int hooks=0,removed=0,kept=0;
  static String H="Lcom/sync/cinderbox/cloud/CloudHooks;";
  static Method method(Method m,MethodImplementation impl) {
    return new ImmutableMethod(m.getDefiningClass(),m.getName(),m.getParameters(),m.getReturnType(),m.getAccessFlags(),m.getAnnotations(),m.getHiddenApiRestrictions(),impl);
  }
  static ClassDef transform(ClassDef c) {
    List<Method> methods=new ArrayList<>(); boolean changed=false;
    for(Method m:c.getMethods()) {
      if(c.getType().equals("Lcrc6457ada2a4a424b996/MainActivity;") && m.getName().equals("onCreate")) {
        MutableMethodImplementation body=new MutableMethodImplementation(m.getImplementation());
        if(!m.getParameterTypes().toString().equals("[Landroid/os/Bundle;]")||!m.getReturnType().equals("V")||
           (m.getAccessFlags()&8)!=0||body.getRegisterCount()!=2||body.getInstructions().size()!=2||
           body.getInstructions().get(0).getOpcode()!=Opcode.INVOKE_DIRECT||body.getInstructions().get(1).getOpcode()!=Opcode.RETURN_VOID)
          throw new IllegalStateException("Unexpected pinned MainActivity.onCreate");
        BuilderInstruction35c original=(BuilderInstruction35c)body.getInstructions().get(0);
        MethodReference nativeCreate=(MethodReference)original.getReference();
        if(original.getRegisterCount()!=2||original.getRegisterC()!=0||original.getRegisterD()!=1||
           !nativeCreate.getDefiningClass().equals(c.getType())||!nativeCreate.getName().equals("n_onCreate")||
           !nativeCreate.getParameterTypes().toString().equals("[Landroid/os/Bundle;]")||!nativeCreate.getReturnType().equals("V"))
          throw new IllegalStateException("Pinned MainActivity native create chain differs");
        body.addInstruction(0,new BuilderInstruction35c(Opcode.INVOKE_STATIC,1,0,0,0,0,0,
          new ImmutableMethodReference(H,"requireGameLease",List.of("Landroid/app/Activity;"),"V")));
        methods.add(method(m,body));hooks++;changed=true;
      } else if(c.getType().equals("Lcom/game/cinderbox/launcher/LauncherActivity;") && m.getName().equals("onCreate")) {
        MutableMethodImplementation body=new MutableMethodImplementation(m.getImplementation());
        int count=0;
        for(int i=body.getInstructions().size()-1;i>=0;i--) if(body.getInstructions().get(i).getOpcode()==Opcode.RETURN_VOID) {
          body.addInstruction(i,new BuilderInstruction35c(Opcode.INVOKE_STATIC,2,body.getRegisterCount()-2,body.getRegisterCount()-1,0,0,0,new ImmutableMethodReference(H,"install",List.of("Landroid/app/Activity;","Landroid/os/Bundle;"),"V")));count++;
        }
        if(count!=1)throw new IllegalStateException("Unexpected Launcher.onCreate");
        methods.add(method(m,body)); hooks++; changed=true;
      } else if(c.getType().equals("Lcom/game/cinderbox/launcher/LauncherActivity;") && m.getName().equals("onSaveInstanceState")) {
        MutableMethodImplementation b=new MutableMethodImplementation(m.getImplementation());
        if(b.getRegisterCount()!=2||b.getInstructions().size()!=2)throw new IllegalStateException("Unexpected save callback");
        b.addInstruction(0,new BuilderInstruction35c(Opcode.INVOKE_STATIC,2,0,1,0,0,0,new ImmutableMethodReference("Lcom/sync/cinderbox/cloud/CloudNavigation;","save",List.of("Landroid/app/Activity;","Landroid/os/Bundle;"),"V")));
        methods.add(method(m,b));hooks++;changed=true;
      } else if(c.getType().equals("Lmono/com/google/android/material/navigation/NavigationBarView_OnItemSelectedListenerImplementor;") && m.getName().equals("onNavigationItemSelected")) {
        if(m.getImplementation().getRegisterCount()!=2)throw new IllegalStateException("Unexpected navigation callback");
        MutableMethodImplementation b=new MutableMethodImplementation(3);
        b.addInstruction(new BuilderInstruction35c(Opcode.INVOKE_STATIC,1,2,0,0,0,0,new ImmutableMethodReference("Lcom/sync/cinderbox/cloud/CloudNavigation;","intercept",List.of("Landroid/view/MenuItem;"),"Z")));
        b.addInstruction(new BuilderInstruction11x(Opcode.MOVE_RESULT,0));
        b.addInstruction(new BuilderInstruction10x(Opcode.NOP));
        b.addInstruction(new BuilderInstruction11x(Opcode.RETURN,0));
        b.addInstruction(new BuilderInstruction35c(Opcode.INVOKE_DIRECT,2,1,2,0,0,0,new ImmutableMethodReference(c.getType(),"n_onNavigationItemSelected",List.of("Landroid/view/MenuItem;"),"Z")));
        b.addInstruction(new BuilderInstruction11x(Opcode.MOVE_RESULT,0));b.addInstruction(new BuilderInstruction11x(Opcode.RETURN,0));
        b.replaceInstruction(2,new BuilderInstruction21t(Opcode.IF_EQZ,0,b.newLabelForIndex(4)));
        methods.add(method(m,b));hooks++;changed=true;
      } else if(c.getType().equals("Lcom/game/cinderbox/launcher/LauncherActivity_LauncherBackCallback;") && m.getName().equals("handleOnBackPressed")) {
        if(m.getImplementation().getRegisterCount()!=1)throw new IllegalStateException("Unexpected back callback");
        MutableMethodImplementation b=new MutableMethodImplementation(2);
        b.addInstruction(new BuilderInstruction35c(Opcode.INVOKE_STATIC,0,0,0,0,0,0,new ImmutableMethodReference("Lcom/sync/cinderbox/cloud/CloudNavigation;","back",List.of(),"Z")));
        b.addInstruction(new BuilderInstruction11x(Opcode.MOVE_RESULT,0));b.addInstruction(new BuilderInstruction10x(Opcode.NOP));b.addInstruction(new BuilderInstruction10x(Opcode.RETURN_VOID));
        b.addInstruction(new BuilderInstruction35c(Opcode.INVOKE_DIRECT,1,1,0,0,0,0,new ImmutableMethodReference(c.getType(),"n_handleOnBackPressed",List.of(),"V")));
        b.addInstruction(new BuilderInstruction10x(Opcode.RETURN_VOID));b.replaceInstruction(2,new BuilderInstruction21t(Opcode.IF_EQZ,0,b.newLabelForIndex(4)));
        methods.add(method(m,b));hooks++;changed=true;
      } else if(c.getType().equals("Lmono/android/view/View_OnClickListenerImplementor;") && m.getName().equals("onClick")) {
        MutableMethodImplementation b=new MutableMethodImplementation(3);
        b.addInstruction(new BuilderInstruction35c(Opcode.INVOKE_STATIC,2,1,2,0,0,0,new ImmutableMethodReference(H,"intercept",List.of("Ljava/lang/Object;","Landroid/view/View;"),"Z")));
        b.addInstruction(new BuilderInstruction11x(Opcode.MOVE_RESULT,0));
        b.addInstruction(new BuilderInstruction10x(Opcode.NOP));
        b.addInstruction(new BuilderInstruction10x(Opcode.RETURN_VOID));
        b.addInstruction(new BuilderInstruction35c(Opcode.INVOKE_DIRECT,2,1,2,0,0,0,new ImmutableMethodReference(c.getType(),"n_onClick",List.of("Landroid/view/View;"),"V")));
        b.addInstruction(new BuilderInstruction10x(Opcode.RETURN_VOID));
        b.replaceInstruction(2,new BuilderInstruction21t(Opcode.IF_EQZ,0,b.newLabelForIndex(4)));
        methods.add(method(m,b)); hooks++;changed=true;
      } else methods.add(m);
    }
    if(!changed)return c;
    return new ImmutableClassDef(c.getType(),c.getAccessFlags(),c.getSuperclass(),c.getInterfaces(),c.getSourceFile(),c.getAnnotations(),c.getFields(),methods);
  }
  public static void main(String[] a)throws Exception {
    if(a.length<2)throw new IllegalArgumentException("output dex followed by source dex files");
    DexPool out=new DexPool(Opcodes.forApi(26)); Set<String> seen=new HashSet<>();
    for(int n=1;n<a.length;n++)for(ClassDef c:DexFileFactory.loadDexFile(new File(a[n]),Opcodes.forApi(35)).getClasses()) {
      if(c.getType().startsWith("Lkotlin/")||c.getType().startsWith("Lkotlinx/coroutines/")||c.getType().startsWith("L_COROUTINE/")){removed++;continue;}
      if(!seen.add(c.getType()))throw new IllegalStateException("duplicate "+c.getType());
      out.internClass(transform(c)); kept++;
    }
    if(hooks!=6)throw new IllegalStateException("Expected exactly 6 hooks, got "+hooks);
    FileDataStore f=new FileDataStore(new File(a[0]));try {out.writeTo(f);}finally{f.close();}
    System.out.printf("{\"hooks\":%d,\"removedLegacyRuntimeClasses\":%d,\"retainedHostClasses\":%d}%n",hooks,removed,kept);
  }
}
