"""Copy an explicit, source-only allowlist from an existing integration workspace.

No credentials, build products, APKs, game data or runtime evidence are copied.
This helper never commits, pushes, authenticates or contacts a network service.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil

REPOSITORY = Path(__file__).resolve().parents[1]
DESTINATION = REPOSITORY / "integration/Cinderbox-Cloud"
FOLDERS = ("cloud-core", "cloud-android", "cloud-network", "bridge", "tools")
ROOT_FILES = ("build-cloud.ps1", "build-host.ps1")
EXTENSIONS = {".java", ".kt", ".py", ".ps1", ".cs", ".csproj", ".json", ".md", ".txt", ".Companion"}
EXCLUDED = {"build", "bin", "obj", "artifacts", "__pycache__", ".tooling", ".gradle", "signing", "evidence", "dist", ".tools", ".git"}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def selected(source: Path) -> list[Path]:
    result = []
    for folder in FOLDERS:
        for path in sorted((source / folder).rglob("*")):
            relative = path.relative_to(source)
            if not path.is_file() or path.suffix not in EXTENSIONS or EXCLUDED.intersection(relative.parts):
                continue
            if path.is_symlink() or not path.resolve().is_relative_to(source):
                raise ValueError("Linked source is not allowed: " + relative.as_posix())
            result.append(path)
    result.extend(source / name for name in ROOT_FILES)
    return sorted(result)


def check_content(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    if re.search(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----", text):
        raise ValueError("Private-key material found in an allowlisted file")
    if re.search(r"\b(?:gh[pousr]_[A-Za-z0-9_]{30,}|github_pat_[A-Za-z0-9_]{30,})\b", text):
        raise ValueError("GitHub-token-shaped material found in an allowlisted file")
    if re.search(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s]+", text):
        raise ValueError("Machine-specific home directory found in an allowlisted file")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="Existing Cinderbox-Cloud source directory")
    parser.add_argument("--check", action="store_true", help="Verify the published copy without writing")
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    if source == DESTINATION.resolve() or source.is_relative_to(DESTINATION.resolve()):
        raise ValueError("Select the external integration source, not the publication copy")
    paths = selected(source)
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(path.name)
        check_content(path)
    records = []
    for path in paths:
        relative = path.relative_to(source)
        destination = DESTINATION / relative
        if not destination.resolve().is_relative_to(DESTINATION.resolve()):
            raise ValueError("Destination escaped the source publication directory")
        if args.check:
            if not destination.is_file() or sha(destination) != sha(path):
                raise ValueError("Published source differs: " + relative.as_posix())
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)
        records.append({"path": relative.as_posix(), "sha256": sha(path), "bytes": path.stat().st_size})
    manifest = {"schema_version": 1, "scope": "Source-only integration snapshot; no private evidence or binary build inputs",
                "source_files": records, "files": len(records), "bytes": sum(item["bytes"] for item in records)}
    manifest_path = REPOSITORY / "integration/SOURCE-MANIFEST.json"
    if args.check:
        if json.loads(manifest_path.read_text(encoding="utf-8")) != manifest:
            raise ValueError("Source manifest differs")
    else:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    print(json.dumps({"ok": True, "check_only": args.check, "files": manifest["files"], "bytes": manifest["bytes"]}))


if __name__ == "__main__":
    main()
