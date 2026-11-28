import java.io.File;
import com.android.tools.smali.dexlib2.*;
import com.android.tools.smali.dexlib2.iface.*;
import com.android.tools.smali.dexlib2.iface.instruction.*;
import com.android.tools.smali.dexlib2.iface.reference.*;
public final class InspectNavigationDex {
 public static void main(String[] args)throws Exception{
  for(String file:args) for(ClassDef c:DexFileFactory.loadDexFile(new File(file),Opcodes.forApi(35)).getClasses())
   if(c.getType().contains("OnItemSelectedListenerImplementor")||c.getType().contains("LauncherBackCallback")||c.getType().equals("Lcom/game/cinderbox/launcher/LauncherActivity;")){
    System.out.println(c.getType()+" extends "+c.getSuperclass());
    for(Method m:c.getMethods()){
     System.out.println(m.getName()+m.getParameterTypes()+m.getReturnType()+" flags="+m.getAccessFlags());
     if(m.getImplementation()!=null){System.out.println(" registers="+m.getImplementation().getRegisterCount());for(Instruction i:m.getImplementation().getInstructions()){
      System.out.println(" "+i.getOpcode()+(i instanceof ReferenceInstruction?" "+((ReferenceInstruction)i).getReference():""));
     }}
    }
   }
 }
}
