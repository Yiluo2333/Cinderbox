"""Compile the IPC/runtime production scope against pinned Android APIs."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'cloud-android/src').is_dir())
BASE = ROOT / 'build/review-harnesses/ipc/production-classes'
EVIDENCE = ROOT / 'evidence/cloud3-runtime-ipc'
BASE.mkdir(parents=True, exist_ok=True)
EVIDENCE.mkdir(parents=True, exist_ok=True)
tools = ROOT.parent / '.tools'
android = tools / 'android-sdk/platforms/android-35/android.jar'
network = ROOT / 'cloud-network/build/network.jar'
manifest = json.loads((ROOT / 'cloud-network/build/runtime-jars.json').read_text(encoding='utf-8'))
classpath = [android, network, *[Path(p) for p in manifest['runtime_jars']]]
names = ['CloudRuntime', 'CloudIpc', 'CloudPaths', 'SnapshotQueueGate', 'CloudJobService']
production = [ROOT / f'cloud-android/src/com/sync/cinderbox/cloud/{name}.java' for name in names]
sources = sorted((ROOT / 'cloud-core/src/main/java').rglob('*.java')) + production
command = [str(tools / 'jdk-17.0.21.1+2/bin/javac.exe'), '-J-Duser.language=en', '-J-Duser.country=US', '-J-Dfile.encoding=UTF-8', '-encoding', 'UTF-8', '-source', '11', '-target', '11', '-cp', os.pathsep.join(map(str, classpath)), '-d', str(BASE), *map(str, sources)]
result = subprocess.run(command, text=True, encoding='utf-8', errors='replace', capture_output=True)
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
report = {'passed': result.returncode == 0, 'exit_code': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr, 'source_sha256': {str(p.relative_to(ROOT)): sha(p) for p in production}, 'android_jar_sha256': sha(android), 'network_jar_sha256': sha(network), 'compiled_class_count': len(list(BASE.rglob('*.class'))), 'scope': 'Compile-only production Runtime/IPC/Paths/queue gate/JobService and core against Android 35 and pinned network runtime jars. No UI or APK build; no device or Steam access.', 'real_account_used': False, 'device_used': False}
(EVIDENCE / 'android-compile.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
(EVIDENCE / 'android-compile.txt').write_text(result.stdout + result.stderr, encoding='utf-8')
print(result.stdout + result.stderr)
print(f"Android API production compile {'passed' if report['passed'] else 'failed'}: {report['compiled_class_count']} classes")
raise SystemExit(result.returncode)
