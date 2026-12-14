#!/usr/bin/env python3
"""Freeze installed AGX Python package files for rollback review, never restore.

Run through project.py with its Jetson lease. Contents are private and may
include site configuration. This covers disk files, not live process memory,
device state, external SDKs, ROS queues, services or the system proxy.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile, ZIP_DEFLATED

PACKAGES = ("agx_arm_bridge", "agx_arm_ctrl", "agx_chassis_bridge",
            "agx_task_workflow", "agx_studio_common", "agx_studio_web",
            "valve_detector", "valve_perception")
SRC = Path("src/agx_arm_ros/src")
WEB = "agx_studio_web"
ROOT = Path(__file__).resolve().parents[1]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def inventory(root, archive=None):
    """Record symlink edges separately. Only opaque, digest-named objects go in ZIP."""
    entries, saved = {}, set()
    roots = [Path("install") / name for name in PACKAGES]
    roots += [Path("build") / WEB, SRC / WEB, Path("deploy/web-login")]
    allowed = [(root / p).absolute() for p in roots]

    if any(base.resolve(strict=True) != base for base in allowed):
        raise ValueError("redirected inventory root")

    def visit(path):
        path = Path(os.path.abspath(path))
        if not any(path.is_relative_to(base) for base in allowed):
            raise ValueError("unexpected link outside inventory")
        if path.parent.resolve(strict=True) != path.parent:
            raise ValueError("redirected inventory parent")
        name = path.relative_to(root).as_posix()
        if name in entries:
            return
        info = path.lstat()
        meta = dict(mode=stat.S_IMODE(info.st_mode), uid=info.st_uid, gid=info.st_gid)
        if path.is_symlink():
            target = os.readlink(path)
            if not any(path.resolve(strict=True).is_relative_to(base) for base in allowed):
                raise ValueError("unexpected resolved inventory target")
            entries[name] = dict(meta, link=target)
            target_path = path.parent / target
            if target_path.is_dir():
                if path != root / "build" / WEB / WEB or target_path.resolve() != root / SRC / WEB / WEB:
                    raise ValueError("unexpected directory link")
                return
            visit(target_path)
        elif stat.S_ISREG(info.st_mode):
            raw = path.read_bytes()
            key = digest(raw)
            entries[name] = dict(meta, sha256=key, size=len(raw))
            if archive is not None and key not in saved:
                archive.writestr("objects/" + key, raw)
                saved.add(key)
        else:
            raise ValueError("expected a regular file or link")

    for package in PACKAGES:
        base = root / "install" / package
        if not base.is_dir() or base.is_symlink():
            raise ValueError("missing or redirected installation: " + package)
        for path in sorted(base.rglob("*")):
            if "__pycache__" in path.parts or path.name.endswith(".pyc") or ".before-" in path.name:
                continue
            if path.is_symlink() or not path.is_dir():
                visit(path)
    web_build = root / "build" / WEB
    web_source = root / SRC / WEB
    visit(web_build / WEB)
    for path in sorted((web_source / WEB).rglob("*.py")):
        visit(path)
    for path in sorted((web_source / "static").glob("*")):
        if path.suffix in {".html", ".js", ".mjs", ".css"}:
            visit(path)
    for name in ("login_server.py", "login.html"):
        visit(root / "deploy/web-login" / name)
    return entries


def verify(directory, root):
    raw = (directory / "manifest.json").read_bytes()
    if digest(raw) != (directory / "manifest.sha256").read_text().strip():
        raise ValueError("manifest digest mismatch")
    expected = json.loads(raw)["entries"]
    keys = {v["sha256"] for v in expected.values() if "sha256" in v}
    with ZipFile(directory / "payload.zip") as archive:
        if sorted(archive.namelist()) != sorted("objects/" + k for k in keys):
            raise ValueError("inventory payload set mismatch")
        for key in keys:
            if digest(archive.read("objects/" + key)) != key:
                raise ValueError("inventory payload digest mismatch")
    actual = inventory(root)
    drift = sorted(k for k in expected.keys() | actual.keys() if expected.get(k) != actual.get(k))
    print("manifest", digest(raw), "paths", len(expected), "objects", len(keys), "drift", len(drift))
    if drift:
        print("changed paths", *drift[:20], sep="\n")
        raise ValueError("installed files differ from snapshot")


def capture(root, private):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    directory = Path(tempfile.mkdtemp(prefix="runtime-inventory-", dir=private))
    print("private inventory", directory, flush=True)
    with ZipFile(directory / "payload.zip", "x", ZIP_DEFLATED) as archive:
        entries = inventory(root, archive)
    manifest = dict(entries=entries, captured_ns=time.time_ns(), root=str(root),
                    head=git("rev-parse", "HEAD"), upstream=git("rev-parse", "@{u}"),
                    branch=git("branch", "--show-current"), packages=PACKAGES)
    raw = json.dumps(manifest, sort_keys=True, indent=2).encode() + b"\n"
    (directory / "manifest.json").write_bytes(raw)
    (directory / "manifest.sha256").write_text(digest(raw) + "\n")
    verify(directory, root)
    return directory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--capture", action="store_true")
    action.add_argument("--verify", type=Path, metavar="PRIVATE_DIRECTORY")
    args = parser.parse_args()
    subprocess.run([sys.executable, "-B", "tools/check_workspace.py"], cwd=ROOT, check=True)
    private = ROOT / "runtime-private"
    if private.is_symlink() or not private.is_dir():
        parser.error("private directory required")
    if args.capture:
        subprocess.run([sys.executable, "-B", "tools/project_entry.py", "assert-lease"],
                       cwd=ROOT, check=True)
        os.umask(0o077)
        capture(ROOT, private)
    else:
        directory = args.verify.resolve(strict=True)
        if directory.parent != private or not directory.name.startswith("runtime-inventory-"):
            parser.error("select a private inventory directory")
        verify(directory, ROOT)


if __name__ == "__main__":
    main()
