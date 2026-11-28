"""Reproduce the two failures against exact archived pre-fix Java sources.

Runs existing current test harnesses in isolated build directories. Production
Java files are never modified. Both expected failures must actually occur.
"""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "evidence/cloud3-navigation-theme"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    result = {
        "scope": "Current regression tests fail against exact pre-fix source snapshots; no production source is modified and neither log is a device test",
        "command": "python tools/review-harnesses/run_visual_regression_baselines.py",
    }
    cases = [
        ("navigation", "test_cloud_navigation", "CloudNavigation.java.before-reassert", "CloudNavigation.java", "1bdba2bc3972733c301bbce3b60102fa1ba9c12795dff66d641e2e78ee49851d", "navigation-reassert-baseline.log", "AssertionError: play visibility"),
        ("textButtons", "test_cloud_fragment_text_buttons", "CloudFragment.java.before-text-color", "CloudFragment.java", "9fc1d5d230cd3b28f9dee7d399774ccdeab985ea9aba3c14ba8d1488fc186696", "text-button-baseline.log", "AssertionError: bumblebee.json: page text button uses app.icon"),
    ]
    for name, module, archived, java_name, expected_sha, log_name, failure in cases:
        snapshot = EVIDENCE / archived
        if sha(snapshot) != expected_sha:
            raise AssertionError("Archived pre-fix source changed: " + archived)
        build = ROOT / "build" / ("visual-regression-baseline-" + name)
        source = build / "original" / java_name
        source.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(snapshot, source)
        script = "import pathlib,sys;sys.path.insert(0," + repr(str(ROOT / "tools")) + ");import " + module + " as t;t.SOURCE=pathlib.Path(" + repr(str(source)) + ");t.BUILD=pathlib.Path(" + repr(str(build / "harness")) + ");t.main()"
        ran = subprocess.run([sys.executable, "-c", script], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        log = EVIDENCE / log_name
        log.write_bytes(ran.stdout)
        if ran.returncode != 1 or failure.encode("ascii") not in ran.stdout:
            raise AssertionError("Expected original-source failure was not reproduced: " + name)
        result[name] = {
            "sourceSnapshot": snapshot.relative_to(ROOT).as_posix(),
            "sourceSha256": expected_sha,
            "testPath": "tools/" + module + ".py",
            "testSha256": sha(ROOT / "tools" / (module + ".py")),
            "exitCode": ran.returncode,
            "failure": failure,
            "log": log.relative_to(ROOT).as_posix(),
            "logSha256": sha(log),
        }
    (EVIDENCE / "visual-regression-baselines.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("PASS visual regression baselines: both expected failures reproduced against exact pre-fix source snapshots")


if __name__ == "__main__":
    main()
