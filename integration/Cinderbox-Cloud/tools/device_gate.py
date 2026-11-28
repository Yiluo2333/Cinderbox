"""Record an authorized MuMu host smoke run without clearing data or changing permissions."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
ADB = ROOT.parent / '.tools/android-sdk/platform-tools/adb.exe'


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial', default='127.0.0.1:16384')
    parser.add_argument('--package', choices=['com.game.cinderbox', 'com.sync.cinderbox'], required=True)
    parser.add_argument('--name', required=True)
    args = parser.parse_args()
    if any(character not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_' for character in args.name):
        raise ValueError('Evidence name must be a simple filename stem.')
    destination = ROOT / 'evidence' / args.name
    destination.mkdir(parents=True, exist_ok=True)

    def adb(*parts: str, binary: bool = False):
        completed = subprocess.run([str(ADB), '-s', args.serial, *parts],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if binary:
            if completed.returncode:
                raise RuntimeError(completed.stderr.decode('utf-8', errors='replace'))
            return completed.stdout
        return {'exit_code': completed.returncode,
                'stdout': completed.stdout.decode('utf-8', errors='replace'),
                'stderr': completed.stderr.decode('utf-8', errors='replace')}

    component = f'{args.package}/com.game.cinderbox.launcher.LauncherActivity'
    report = {'recorded_at': datetime.now(timezone(timedelta(hours=8))).isoformat(),
              'serial': args.serial, 'package': args.package,
              'scope': 'launcher-host-smoke-only; no account login or game operation',
              'installed_apk': adb('shell', 'pm', 'path', args.package),
              'start': adb('shell', 'am', 'start', '-W', '-n', component)}
    time.sleep(8)
    report['pid'] = adb('shell', 'pidof', args.package)
    report['window'] = adb('shell', 'dumpsys', 'window', 'windows')
    pid = report['pid']['stdout'].strip().split()
    log_args = ['logcat', '-d', '-t', '1500']
    if pid:
        log_args += [f'--pid={pid[0]}']
    report['logcat'] = adb(*log_args)
    (destination / 'logcat.txt').write_text(report['logcat']['stdout'] + report['logcat']['stderr'], encoding='utf-8')
    report['ui_dump'] = adb('shell', 'uiautomator', 'dump', '/sdcard/cinderbox-cloud-host-ui.xml')
    ui = adb('shell', 'cat', '/sdcard/cinderbox-cloud-host-ui.xml')
    (destination / 'ui.xml').write_text(ui['stdout'], encoding='utf-8')
    (destination / 'screen.png').write_bytes(adb('exec-out', 'screencap', '-p', binary=True))
    report['game_files'] = adb('shell', 'ls', '-ld',
                               '/sdcard/StardewValley/desktop/GameFiles',
                               '/sdcard/StardewValley/mobile/GameFiles',
                               '/sdcard/StardewValley/smapi-internal')
    report['gameplay_verified'] = False
    report['cloud_sync_verified'] = False
    (destination / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key: report[key] for key in ['recorded_at', 'package', 'start', 'pid', 'game_files',
                                                'gameplay_verified', 'cloud_sync_verified']}, ensure_ascii=False, indent=2))
    print(f'Evidence directory: {destination}')


if __name__ == '__main__':
    main()
