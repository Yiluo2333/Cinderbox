"""Build the signed StardewCloudBox release APK; no user session inputs are read."""
from __future__ import annotations
import argparse, copy, hashlib, json, os, re, struct, sys, zipfile
from pathlib import Path
from build_host import ROOT, TOOLS, SOURCE_SHA256, RELEASE_CERT_SHA256, digest, run, release_signing_material, is_old_signature

def dex_classes(data):
    if data[:4]!=b'dex\n': raise ValueError('Not DEX')
    ns,so=struct.unpack_from('<II',data,56); nt,to=struct.unpack_from('<II',data,64);nc,co=struct.unpack_from('<II',data,96)
    def string(i):
        pos=struct.unpack_from('<I',data,so+i*4)[0]
        while data[pos]&128:pos+=1
        pos+=1
        return data[pos:data.index(b'\0',pos)].decode('utf-8','replace')
    return {string(struct.unpack_from('<I',data,to+4*struct.unpack_from('<I',data,co+32*i)[0])[0]) for i in range(nc)}

def build(source,skip_network=False,skip_bridge=False):
    from axml import patch_manifest, NEW_LABEL, NEW_VERSION_NAME, NEW_VERSION_CODE
    from patch_resources import patch_resources, verify_resources
    from cloud_manifest import add_cloud_components
    from verify_host import patch_native_identity
    from patch_managed import patch_managed, patch_core_updates
    from patch_store import patch_store, extract_assemblies
    from build_ui_classpath import prepare as prepare_ui_classpath
    source=source.resolve(strict=True)
    if digest(source)!=SOURCE_SHA256:raise ValueError('Unknown host APK')
    work=ROOT/'build/cloud';work.mkdir(parents=True,exist_ok=True)
    evidence=ROOT/'evidence';evidence.mkdir(exist_ok=True)
    java=TOOLS/'jdk-17.0.21.1+2/bin'; bt=TOOLS/'android-sdk/build-tools/35.0.0'; android=TOOLS/'android-sdk/platforms/android-35/android.jar'
    key,password=release_signing_material(java.parent)
    network_source_sha256={p.relative_to(ROOT).as_posix():digest(p) for p in sorted((ROOT/'cloud-network/src/main').rglob('*.kt'))}
    core_log=run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'cloud-core/build.ps1')])
    (evidence/'core-tests-jvm.txt').write_text(core_log,encoding='utf-8')
    if not skip_network:
        network_log=run([sys.executable,str(ROOT/'tools/build_cloud_network.py'),'--test'])
        (evidence/'network-build-tests.txt').write_text(network_log,encoding='utf-8')
        if any(digest(ROOT/name)!=value for name,value in network_source_sha256.items()):raise ValueError('Network source changed during compilation')
    if not skip_bridge:
        bridge_log=run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'bridge/build.ps1')])
        (evidence/'bridge-build-tests.txt').write_text(bridge_log,encoding='utf-8')
    net=json.loads((ROOT/'cloud-network/build/runtime-jars.json').read_text(encoding='utf-8'))
    jars=[Path(p) for p in net['runtime_jars']]
    zxing=sorted((TOOLS/'gradle-cache/caches/modules-2/files-2.1/com.google.zxing/core/3.5.3').rglob('*.jar'))
    if len(zxing)!=1:raise ValueError('Missing pinned ZXing 3.5.3 for Steam QR')
    jars+=zxing
    lib=TOOLS/'android-sdk/cmdline-tools/latest/lib'
    tooljars=[p for p in lib.rglob('*.jar') if re.match(r'^(smali-dexlib2|guava-|failureaccess|jsr305)',p.name)]
    toolcp=os.pathsep.join(map(str,tooljars));toolclasses=work/'tool-classes';toolclasses.mkdir(exist_ok=True)
    run([str(java/'javac.exe'),'-encoding','UTF-8','-cp',toolcp,'-d',str(toolclasses),str(ROOT/'tools/DexHostPatch.java')])
    with zipfile.ZipFile(source) as original:
        dexpaths=[]
        for name in original.namelist():
            if re.fullmatch(r'classes(?:[0-9]+)?\.dex',name):
                p=work/('source-'+name);p.write_bytes(original.read(name));dexpaths.append(p)
        filtered=work/'host-filtered.dex'
        hook_report=json.loads(run([str(java/'java.exe'),'-cp',toolcp+os.pathsep+str(toolclasses),'DexHostPatch',str(filtered),*map(str,dexpaths)]))
        hosttypes=dex_classes(filtered.read_bytes())
        classes=work/'all-cloud-classes';classes.mkdir(exist_ok=True)
        for stale in classes.rglob('*.class'):stale.unlink()
        # Compile only production sources; never package test fixtures.
        core_sources=sorted((ROOT/'cloud-core/src/main/java').rglob('*.java'))
        ui_sources=sorted((ROOT/'cloud-android/src').rglob('*.java'))
        compile_sources=core_sources+ui_sources
        compile_source_sha256={p.relative_to(ROOT).as_posix():digest(p) for p in compile_sources}
        network=ROOT/'cloud-network/build/network.jar'
        compile_network_sha256=digest(network)
        cp=os.pathsep.join(map(str,[android,network,*prepare_ui_classpath(),*jars]))
        run([str(java/'javac.exe'),'-encoding','UTF-8','-source','11','-target','11','-cp',cp,'-d',str(classes),*map(str,compile_sources)])
        if any(digest(ROOT/name)!=value for name,value in compile_source_sha256.items()):raise ValueError('Production source changed during compilation')
        if digest(network)!=compile_network_sha256:raise ValueError('Network jar changed during production compilation')
        cloudjar=work/'cloud-android-core.jar'
        with zipfile.ZipFile(cloudjar,'w',zipfile.ZIP_DEFLATED) as out:
            for f in sorted(classes.rglob('*.class')):out.write(f,f.relative_to(classes).as_posix())
        compile_jar_sha256=digest(cloudjar)
        seen=set(hosttypes);newjars=[];resource_map={};duplicates=[];class_count=0
        for index,p in enumerate([cloudjar,network,*jars]):
            dest=work/f'input-{index:02d}.jar'
            with zipfile.ZipFile(p) as z,zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as out:
                for info in z.infolist():
                    name=info.filename
                    if name.endswith('/') or name=='module-info.class' or name.startswith('META-INF/versions/'):continue
                    data=z.read(info)
                    if name.endswith('.class'):
                        typ='L'+name[:-6]+';'
                        if typ in seen:
                            if name.startswith(('org/jetbrains/annotations/','org/intellij/lang/annotations/')):duplicates.append(name);continue
                            raise ValueError(f'Duplicate program class {name} in {p}')
                        if name.startswith(('androidx/','android/support/')):raise ValueError('New AndroidX dependency forbidden: '+name)
                        seen.add(typ);class_count+=1;out.writestr(name,data)
                    elif not (name.startswith('META-INF/') and not name.startswith('META-INF/services/')):
                        if name in resource_map and resource_map[name]!=data:
                            if name.startswith('META-INF/services/'):resource_map[name]+=b'\n'+data
                            else:raise ValueError('Conflicting Java runtime resource '+name)
                        else:resource_map[name]=data
            newjars.append(dest)
        dexout=work/'dex';dexout.mkdir(exist_ok=True)
        for old in dexout.glob('classes*.dex'):old.unlink()
        args=['--min-api','26','--lib',str(android),'--output',str(dexout),str(filtered),*map(str,newjars)]
        response=work/'d8.args';response.write_text(chr(10).join(chr(34)+str(a).replace(chr(92),'/')+chr(34) for a in args),encoding='utf-8')
        d8log=run([str(java/'java.exe'),'-Xmx4g','-cp',str(bt/'lib/d8.jar'),'com.android.tools.r8.D8',*args])
        (evidence/'cloud-d8.txt').write_text(d8log,encoding='utf-8')
        produced=sorted(dexout.glob('classes*.dex'));allclasses=set()
        for p in produced:
            types=dex_classes(p.read_bytes())
            if types&allclasses:raise ValueError('Duplicate final DEX classes')
            allclasses|=types
        # D8 may add desugaring synthetic classes; all declared inputs must remain.
        if not seen.issubset(allclasses):raise ValueError('DEX dropped declared input classes')
        manifest,identity=patch_manifest(original.read('AndroidManifest.xml'));manifest,components=add_cloud_components(manifest)
        resources,resources_report=patch_resources(original.read('resources.arsc'))
        native,native_report=patch_native_identity(original.read('lib/arm64-v8a/libxamarin-app.so'))
        original_store=original.read('lib/arm64-v8a/libassembly-store.so')
        hostdlls=extract_assemblies(original_store,['Cinderbox.dll','Cinderbox.Core.dll'])
        dll,managed_report=patch_managed(hostdlls['Cinderbox.dll'])
        coredll,core_update_report=patch_core_updates(hostdlls['Cinderbox.Core.dll'])
        store,store_report=patch_store(original_store,{'Cinderbox.dll':dll,'Cinderbox.Core.dll':coredll})
        bridge=ROOT/'bridge/artifacts';index={'schemaVersion':1,'files':[]}
        bridgefiles={}
        for name in ['Cinderbox.CloudBridge.dll','manifest.json']:
            p=bridge/name;data=p.read_bytes();bridgefiles['assets/cloud-bridge/'+name]=data;index['files'].append({'name':name,'sha256':hashlib.sha256(data).hexdigest()})
        bridgefiles['assets/cloud-bridge/index.json']=json.dumps(index,ensure_ascii=False).encode()
        notices=ROOT/'cloud-network/build/third-party-notices.zip'
        if not notices.is_file():raise ValueError('Missing dependency license archive')
        bridgefiles['assets/cloud-licenses/third-party-notices.zip']=notices.read_bytes()
        bridgefiles['assets/cloud-licenses/README.txt']=b'Third-party dependency metadata and license notices. Source and build records accompany the release APK.\n'
        with zipfile.ZipFile(zxing[0]) as qrjar:
            for name in qrjar.namelist():
                if name.startswith('META-INF/') and any(word in name.upper() for word in ('LICENSE','NOTICE')):
                    bridgefiles['assets/cloud-licenses/zxing-3.5.3/'+name.rsplit('/',1)[-1]]=qrjar.read(name)
        for pom in zxing[0].parent.parent.glob('*/core-3.5.3.pom'):
            bridgefiles['assets/cloud-licenses/zxing-3.5.3/core-3.5.3.pom']=pom.read_bytes()
        replacements={'AndroidManifest.xml':manifest,'resources.arsc':resources,'lib/arm64-v8a/libxamarin-app.so':native,'lib/arm64-v8a/libassembly-store.so':store,**{p.name:p.read_bytes() for p in produced},**bridgefiles}
        removed=[];unsigned=work/'cloud-unsigned.apk'
        with zipfile.ZipFile(unsigned,'w',allowZip64=True) as out:
            for info in original.infolist():
                name=info.filename
                if (is_old_signature(name) or re.fullmatch(r'classes(?:[0-9]+)?\.dex',name) or name.startswith(('kotlin/','kotlinx/coroutines/','_COROUTINE/')) or name=='DebugProbesKt.bin' or name.endswith('.kotlin_module')):removed.append(name);continue
                data=replacements.pop(name,original.read(info))
                if name in resource_map:
                    incoming=resource_map.pop(name)
                    if name.startswith('META-INF/services/'):data=b'\n'.join(sorted(set(data.splitlines()+incoming.splitlines())))+b'\n'
                    elif data!=incoming:raise ValueError('Host Java resource conflict: '+name)
                out.writestr(copy.copy(info),data)
            for name,data in {**replacements,**resource_map}.items():
                info=zipfile.ZipInfo(name,(2026,11,28,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;out.writestr(info,data)
    aligned=work/'cloud-aligned.apk';signed=ROOT/('dist/StardewCloudBox-'+NEW_VERSION_NAME+'.apk')
    run([str(bt/'zipalign.exe'),'-f','-P','16','4',str(unsigned),str(aligned)])
    run([str(java/'java.exe'),'-jar',str(bt/'lib/apksigner.jar'),'sign','--ks',str(key),'--ks-key-alias','cinderbox-cloud','--ks-pass','file:'+str(password),'--out',str(signed),str(aligned)])
    signature=run([str(java/'java.exe'),'-jar',str(bt/'lib/apksigner.jar'),'verify','--verbose','--print-certs',str(signed)])
    if RELEASE_CERT_SHA256 not in signature.lower():raise ValueError('Signed release certificate changed')
    (evidence/'cloud-signature.txt').write_text(signature,encoding='utf-8')
    run([str(bt/'zipalign.exe'),'-c','-P','16','4',str(signed)])
    (evidence/'cloud-badging.txt').write_text(run([str(bt/'aapt.exe'),'dump','badging',str(signed)]),encoding='utf-8')
    (evidence/'cloud-manifest.txt').write_text(run([str(bt/'aapt.exe'),'dump','xmltree',str(signed),'AndroidManifest.xml']),encoding='utf-8')
    protected=0
    with zipfile.ZipFile(source) as before,zipfile.ZipFile(signed) as after:
        for name in before.namelist():
            if name=='resources.arsc':
                resources_verification=verify_resources(before.read(name),after.read(name))
            elif name.startswith(('res/','assets/','lib/')) and name not in ('lib/arm64-v8a/libxamarin-app.so','lib/arm64-v8a/libassembly-store.so'):
                if before.read(name)!=after.read(name):raise ValueError('Unrelated host member modified: '+name)
                protected+=1
    report={'stage':'single-apk-stable-release','application_name':NEW_LABEL,'version_name':NEW_VERSION_NAME,'version_code':NEW_VERSION_CODE,'package':'com.sync.cinderbox','source_sha256':SOURCE_SHA256,'artifact':str(signed),'artifact_sha256':digest(signed),'bytes':signed.stat().st_size,'certificate_sha256':RELEASE_CERT_SHA256,'signature_verified':True,'zip_alignment_verified':True,'cloud_code_compiled':True,'game_runtime_verified':False,'real_steam_sync_verified':False,'phone_verified':False,'host_gate_override':'User requested cloud implementation first; phone gameplay verification deferred. MuMu __errno_location blocker retained.','hooks':hook_report,'new_program_classes':class_count,'dex_files':len(produced),'final_classes':len(allclasses),'duplicate_annotation_definitions_removed':duplicates,'preserved_host_members':protected,'components':components,'managed_patch':managed_report,'store_patch':store_report,'bridge':index,'dependencies_manifest':str(ROOT/'cloud-network/build/runtime-jars.json')}
    report['resources_patch']=resources_report
    report['resources_verification']=resources_verification
    report['manifest_identity']=identity
    report['build_invocation']={'script':'build-cloud.ps1','skip_network':bool(skip_network),'skip_bridge':bool(skip_bridge)}
    report['core_update_patch']=core_update_report
    report['network_compile']={'rebuilt_from_source':not skip_network,'source_sha256':network_source_sha256,'jar_sha256':compile_network_sha256}
    if digest(cloudjar)!=compile_jar_sha256 or digest(network)!=compile_network_sha256:raise ValueError('Production compile input/output changed before build record')
    report['production_compile']={'passed':True,'java_target':11,'source_sha256':compile_source_sha256,'jar':cloudjar.relative_to(ROOT).as_posix(),'jar_sha256':compile_jar_sha256,'network_jar_sha256':compile_network_sha256}
    (evidence/'cloud-build.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'dist/SHA256SUMS-cloud.txt').write_text(report['artifact_sha256']+'  '+signed.name+'\n',encoding='ascii')
    return {k:report[k] for k in ['stage','artifact','artifact_sha256','bytes','dex_files','final_classes','signature_verified','game_runtime_verified','real_steam_sync_verified']}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,default=ROOT.parent/'Cinderbox-v0.8.1.apk');p.add_argument('--skip-network',action='store_true');p.add_argument('--skip-bridge',action='store_true');a=p.parse_args();print(json.dumps(build(a.source,a.skip_network,a.skip_bridge),ensure_ascii=False,indent=2))
