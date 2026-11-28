"""Build the isolated Kotlin network closure with pinned workspace dependencies.

Does not install, launch, use ADB, or contact Steam. Downloads only missing compiler
artifacts from Maven Central into cloud-network/.tooling, verifying SHA256 sidecars.
The host's AndroidX is deliberately absent from runtime-jars.json.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.request
import urllib.error
import zipfile

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
MODULE = ROOT / 'cloud-network'
BUILD = MODULE / 'build'
CACHE = WORKSPACE / '.tools/gradle-cache/caches/modules-2/files-2.1'
JDK = WORKSPACE / '.tools/jdk-17.0.21.1+2'
ANDROID = WORKSPACE / '.tools/android-sdk/platforms/android-35/android.jar'
MAVEN = 'https://repo.maven.apache.org/maven2/'

KTOR = ['ktor-client-core-jvm', 'ktor-client-cio-jvm', 'ktor-client-websockets-jvm',
        'ktor-http-cio-jvm', 'ktor-websockets-jvm', 'ktor-network-tls-jvm', 'ktor-http-jvm',
        'ktor-events-jvm', 'ktor-sse-jvm', 'ktor-network-jvm', 'ktor-utils-jvm', 'ktor-io-jvm',
        'ktor-websocket-serialization-jvm', 'ktor-serialization-jvm']
RUNTIME = [('in.dragonbra', 'javasteam', '1.8.0'),
           ('com.madgag.spongycastle', 'core', '1.58.0.0'),
           ('com.madgag.spongycastle', 'prov', '1.58.0.0'),
           ('com.google.protobuf', 'protobuf-java', '4.31.1'),
           ('org.jetbrains.kotlin', 'kotlin-stdlib', '2.2.21'),
           ('org.jetbrains.kotlinx', 'kotlinx-coroutines-core-jvm', '1.10.2'),
           ('org.jetbrains.kotlinx', 'kotlinx-coroutines-android', '1.10.2'),
           ('org.jetbrains.kotlinx', 'kotlinx-coroutines-slf4j', '1.10.2'),
           ('com.squareup.okhttp3', 'okhttp-android', '5.3.2', 'aar'),
           ('com.squareup.okhttp3', 'okhttp-coroutines', '5.3.2'),
           ('com.squareup.okio', 'okio-jvm', '3.16.4'),
           ('org.apache.commons', 'commons-lang3', '3.20.0'),
           ('org.slf4j', 'slf4j-api', '2.0.17'),
           ('org.jetbrains.kotlinx', 'kotlinx-io-core-jvm', '0.8.0'),
           ('org.jetbrains.kotlinx', 'kotlinx-io-bytestring-jvm', '0.8.0'),
           ('org.jetbrains.kotlinx', 'kotlinx-serialization-core-jvm', '1.9.0'),
           ('org.jetbrains', 'annotations', '23.0.0')] + [('io.ktor', a, '3.3.3') for a in KTOR]
COMPILER = [('org.jetbrains.kotlin', 'kotlin-compiler-embeddable', '2.2.21'),
            ('org.jetbrains.kotlin', 'kotlin-stdlib', '2.2.21'),
            ('org.jetbrains.kotlin', 'kotlin-script-runtime', '2.2.21'),
            ('org.jetbrains.kotlin', 'kotlin-daemon-embeddable', '2.2.21'),
            ('org.jetbrains.kotlin', 'kotlin-reflect', '1.6.10'),
            ('org.jetbrains.kotlinx', 'kotlinx-coroutines-core-jvm', '1.10.2'),
            ('org.jetbrains', 'annotations', '23.0.0')]

def digest(path):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()

def resolve(group, artifact, version, extension='jar'):
    filename = f'{artifact}-{version}.{extension}'
    paths = list((CACHE / group / artifact / version).glob(f'*/{filename}'))
    if len(paths) == 1:
        return paths[0]
    if len(paths) > 1:
        if len({digest(p) for p in paths}) != 1:
            raise RuntimeError(f'Ambiguous cached artifact: {filename}')
        return paths[0]
    destination = MODULE / '.tooling' / filename
    checksum_file = destination.with_suffix(destination.suffix + '.sha256')
    destination.parent.mkdir(parents=True, exist_ok=True)
    url = MAVEN + group.replace('.', '/') + f'/{artifact}/{version}/{filename}'
    if not checksum_file.is_file() and destination.with_suffix(destination.suffix + '.sha1').is_file():
        checksum_file = destination.with_suffix(destination.suffix + '.sha1')
    if not checksum_file.is_file():
        try:
            checksum = urllib.request.urlopen(url + '.sha256', timeout=45).read().decode().strip().split()[0]
        except urllib.error.HTTPError as error:
            if error.code != 404: raise
            checksum_file = destination.with_suffix(destination.suffix + '.sha1')
            checksum = urllib.request.urlopen(url + '.sha1', timeout=45).read().decode().strip().split()[0]
        if len(checksum) != (64 if checksum_file.suffix == '.sha256' else 40) or any(c not in '0123456789abcdefABCDEF' for c in checksum):
            raise RuntimeError(f'Invalid Maven checksum for {filename}')
        checksum_file.write_text(checksum.lower(), encoding='ascii')
    expected = checksum_file.read_text(encoding='ascii').strip()
    def verified(path):
        with Path(path).open('rb') as handle:
            return hashlib.file_digest(handle, checksum_file.suffix[1:]).hexdigest() == expected
    if not destination.is_file() or not verified(destination):
        print(f'Fetching pinned build dependency {filename}', file=sys.stderr, flush=True)
        temporary = destination.with_suffix(destination.suffix + '.download')
        with urllib.request.urlopen(url, timeout=90) as source, temporary.open('wb') as output:
            while block := source.read(1024 * 1024):
                output.write(block)
        if not verified(temporary):
            raise RuntimeError(f'Maven checksum mismatch: {filename}')
        temporary.replace(destination)
    return destination

def command(arguments):
    result = subprocess.run([str(a) for a in arguments], cwd=ROOT, text=True, encoding='utf-8', errors='replace', capture_output=True)
    if result.stdout: print(result.stdout, file=sys.stderr, end='')
    if result.stderr: print(result.stderr, file=sys.stderr, end='')
    if result.returncode:
        raise RuntimeError(f'{Path(str(arguments[0])).name} exited {result.returncode}')
    return result.stdout

def runtime_artifacts():
    result = []
    for coordinate in RUNTIME:
        path = resolve(*coordinate)
        if coordinate[-1] == 'aar':
            output = BUILD / 'runtime' / f'{coordinate[1]}-{coordinate[2]}-cloud.jar'
            output.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(path) as aar:
                import io
                with zipfile.ZipFile(io.BytesIO(aar.read('classes.jar'))) as classes, zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as jar:
                    for name in classes.namelist():
                        # The facade calls OkHttp.initialize(context) explicitly. No Startup provider,
                        # new AndroidX dependency, or manifest merge is needed in the :cloud process.
                        if name == 'okhttp3/internal/platform/PlatformInitializer.class':
                            continue
                        jar.writestr(name, classes.read(name))
            path = output
        with zipfile.ZipFile(path) as jar:
            if any(n.startswith('androidx/') and n.endswith('.class') for n in jar.namelist()):
                raise RuntimeError(f'New AndroidX class in network runtime: {path}')
        result.append({'coordinate': ':'.join(coordinate[:3]), 'path': str(path.resolve()), 'sha256': digest(path)})
    return result

def run_local_tests(compiler, network_jar, classpath):
    tests = MODULE / 'src/test'
    test_classes = BUILD / 'test-api-classes'
    test_classes.mkdir(exist_ok=True)
    full_classpath = [network_jar, *classpath]
    command([JDK / 'bin/javac.exe', '--release', '11', '-encoding', 'UTF-8',
             '-classpath', os.pathsep.join(map(str, full_classpath)), '-d', test_classes,
             *sorted((tests / 'java').rglob('*.java'))])
    crypto_output = command([JDK / 'bin/java.exe', '--add-opens', 'java.base/sun.security.provider=ALL-UNNAMED',
                             '-cp', os.pathsep.join(map(str, [test_classes, *full_classpath])),
                             'JavaCryptoRuntimeSmoke'])
    if 'CRYPTO_RUNTIME_OK provider=SC' not in crypto_output:
        raise RuntimeError('Steam Android encryption provider smoke test did not finish')
    test_jar = BUILD / 'network-tests.jar'
    command([JDK / 'bin/java.exe', '-Xmx1g', '-cp', os.pathsep.join(map(str, compiler)),
             'org.jetbrains.kotlin.cli.jvm.K2JVMCompiler', '-jvm-target', '11', '-no-stdlib', '-no-reflect',
             '-Xfriend-paths=' + str(network_jar), '-module-name', 'cinderbox_cloud_network_tests',
             '-classpath', os.pathsep.join(map(str, full_classpath)), '-d', test_jar,
             *sorted((tests / 'kotlin').rglob('*.kt'))])
    output = command([JDK / 'bin/java.exe', '-cp', os.pathsep.join(map(str, [test_jar, *full_classpath])),
                      'com.sync.cinderbox.cloud.network.NetworkSafetyTest'])
    count = re.search(r'NETWORK_SAFETY_OK assertions=(\d+)', output)
    if count is None:
        raise RuntimeError('Network safety test did not report successful completion')
    rpc = re.search(r'CLOUD_RPC_RESULT_OK assertions=(\d+) non_ok_results=(\d+) endpoints=(\d+)', output)
    if rpc is None:
        raise RuntimeError('Cloud RPC result regression did not report successful completion')
    download = re.search(r'CLOUD_DOWNLOAD_OK assertions=(\d+) cases=(\d+) real_steam=false http=synthetic', output)
    if download is None:
        raise RuntimeError('Cloud download envelope regression did not report successful completion')
    report = {'ok': True, 'java_api_compile': True, 'network_safety': True,
              'cloud_rpc_result_checks': True, 'cloud_rpc_result_assertions': int(rpc.group(1)),
              'cloud_rpc_non_ok_results': int(rpc.group(2)), 'cloud_rpc_endpoints': int(rpc.group(3)),
              'cloud_download_checks': True, 'cloud_download_assertions': int(download.group(1)),
              'cloud_download_cases': int(download.group(2)), 'cloud_download_http': 'synthetic',
              'android_crypto_runtime': True, 'android_crypto_provider': 'SC',
              'assertions': int(count.group(1)),
              'network_sha256': digest(network_jar), 'real_steam': False, 'android_device': False}
    (BUILD / 'test-results.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report

def write_notices(artifacts):
    licenses = MODULE / 'licenses'
    sources = json.loads((licenses / 'sources.json').read_text(encoding='utf-8'))
    for source in sources:
        path = licenses / source['name']
        if not source.get('ok') or not path.is_file() or digest(path) != source['sha256']:
            raise RuntimeError('Missing or changed pinned dependency license: ' + source['name'])
    destination = BUILD / 'third-party-notices.zip'
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as output:
        output.write(MODULE / 'LICENSE.Companion', 'Cinderbox-Companion/LICENSE.txt')
        for path in sorted(licenses.iterdir()):
            if path.is_file(): output.write(path, 'upstream/' + path.name)
        output.writestr('runtime-artifacts.json', json.dumps(artifacts, indent=2))
        for artifact in artifacts:
            group, name, version = artifact['coordinate'].split(':')
            with zipfile.ZipFile(artifact['path']) as jar:
                for entry in jar.namelist():
                    basename = entry.rsplit('/', 1)[-1].upper()
                    if not entry.endswith('.class') and any(word in basename for word in ('LICENSE', 'NOTICE', 'COPYING')):
                        output.writestr('embedded/' + name + '-' + version + '/' + entry, jar.read(entry))
            poms = sorted((CACHE / group / name / version).glob('*/' + name + '-' + version + '.pom'))
            if poms: output.write(poms[0], 'maven/' + name + '-' + version + '.pom')
    return str(destination.resolve())

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--test', action='store_true', help='Compile the Java consumer contract and run pure JVM safety tests')
    options = parser.parse_args()
    BUILD.mkdir(parents=True, exist_ok=True)
    if not (JDK / 'bin/java.exe').is_file() or not ANDROID.is_file():
        raise RuntimeError('Workspace JDK17 and Android35 platform are required')
    artifacts = runtime_artifacts()
    runtime = [Path(a['path']) for a in artifacts]
    compiler = [resolve(*c) for c in COMPILER]
    core_sources = sorted((ROOT / 'cloud-core/src/main/java').rglob('*.java'))
    if not core_sources:
        raise RuntimeError('cloud-core interfaces must exist before the network build')
    core_classes = BUILD / 'core-classes'
    core_classes.mkdir(exist_ok=True)
    command([JDK / 'bin/javac.exe', '--release', '11', '-encoding', 'UTF-8', '-d', core_classes, *core_sources])
    core_jar = BUILD / 'core-compile.jar'
    command([JDK / 'bin/jar.exe', '--create', '--file', core_jar, '-C', core_classes, '.'])
    sources = sorted((MODULE / 'src/main/kotlin').rglob('*.kt'))
    network_jar = BUILD / 'network.jar'
    classpath = [ANDROID, core_jar, *runtime]
    command([JDK / 'bin/java.exe', '-Xmx2g', '-cp', os.pathsep.join(map(str, compiler)),
             'org.jetbrains.kotlin.cli.jvm.K2JVMCompiler', '-jvm-target', '11', '-no-stdlib', '-no-reflect',
             '-module-name', 'cinderbox_cloud_network', '-classpath', os.pathsep.join(map(str, classpath)),
             '-d', network_jar, *sources])
    seen = {}
    duplicates = []
    for path in [network_jar, *runtime]:
        with zipfile.ZipFile(path) as jar:
            for name in jar.namelist():
                if not name.endswith('.class') or name.endswith('module-info.class'):
                    continue
                if name in seen: duplicates.append({'class': name, 'first': seen[name], 'second': str(path)})
                seen[name] = str(path)
    if duplicates:
        raise RuntimeError(f'Duplicate runtime classes: {duplicates[:10]}')
    tests = run_local_tests(compiler, network_jar, classpath) if options.test else None
    notices_zip = write_notices(artifacts)
    report = {'ok': True, 'network_jar': str(network_jar.resolve()), 'network_sha256': digest(network_jar),
              'core_compile_jar': str(core_jar.resolve()), 'runtime_jars': [str(p.resolve()) for p in runtime],
              'artifacts': artifacts, 'kotlin_compiler_version': '2.2.21', 'jvm_target': 11,
              'android_api': 35, 'androidx_packaged': False, 'runtime_class_count': len(seen),
              'runtime_duplicate_classes': duplicates, 'network_source_count': len(sources),
              'compile_classpath': [str(p.resolve()) for p in classpath],
              'local_tests': tests,
              'notices_zip': notices_zip, 'notices_sha256': digest(notices_zip),
              'tested_against_real_steam': False, 'tested_on_android_device': False}
    destination = BUILD / 'runtime-jars.json'
    destination.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({'ok': True, 'network_jar': report['network_jar'], 'runtime_manifest': str(destination),
                      'runtime_jars': len(runtime), 'class_count': len(seen)}))

if __name__ == '__main__':
    main()
