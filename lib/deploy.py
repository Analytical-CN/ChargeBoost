#!/usr/bin/env python3
"""deploy / rollback-deploy implementation (spec section 8).

Targets come from CB_DEPLOY_TARGETS: tag=serial,tag=serial. Empty means skip.
Before mutating a device the previous module dir is backed up as tar; on failure
the framework calls rollback-deploy to restore every recorded target.
Exit codes: 10 precondition, 20 environment, 30 device/remote error.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(os.environ.get("FRAMEWORK_PROJECT", ".")).resolve()
DIST = PROJECT / "dist"
STATE = PROJECT / ".framework" / "deploy-active.json"
BACKUP_ROOT = PROJECT / ".framework" / "deploy-backup"
BIN = "chargeboostd"
ALL_FILES = ("module.prop", "service.sh", "uninstall.sh", "customize.sh",
             "config.prop", "README.md", BIN)
KILL_SCRIPT = (
    "for p in /proc/[0-9]*; do c=$(tr '\\0' ' ' < \"$p/cmdline\" 2>/dev/null); "
    "case \"$c\" in *chargeboostd*) kill \"${p#/proc/}\" 2>/dev/null;; esac; done; true"
)


class Err(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def log(msg):
    print(msg, file=sys.stderr)


def load_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        raise Err(50, f"read {p} failed: {e}")


def write_json(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".tmp.{os.getpid()}")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def adb_base():
    adb = os.environ.get("CB_ADB", "adb")
    if os.path.sep in adb:
        if not os.path.isfile(adb) or not os.access(adb, os.X_OK):
            raise Err(20, f"adb not executable: {adb}")
        return [adb]
    found = shutil.which(adb)
    if not found:
        raise Err(20, "adb not found in PATH; set CB_ADB")
    return [found]


def adb(serial, args, timeout=30, text=True, stdin=None):
    cmd = adb_base() + (["-s", serial] if serial else []) + args
    try:
        return subprocess.run(cmd, capture_output=True, text=text, timeout=timeout, input=stdin)
    except subprocess.TimeoutExpired:
        raise Err(30, f"adb timeout: {' '.join(cmd[:4])}")
    except OSError as e:
        raise Err(20, f"cannot run adb: {e}")


def shell(serial, script, timeout=30, check=True):
    p = adb(serial, ["shell", script], timeout=timeout)
    if check and p.returncode != 0:
        msg = (p.stderr or p.stdout or "").strip()[:160]
        raise Err(30, f"device command failed ({serial}): {msg or script[:60]}")
    return (p.stdout or "").strip()


def parse_targets():
    raw = os.environ.get("CB_DEPLOY_TARGETS", "").strip()
    if not raw:
        return []
    out, tags, serials = [], set(), set()
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        if "=" not in item:
            raise Err(10, f"CB_DEPLOY_TARGETS entry must be tag=serial: {item!r}")
        tag, serial = (x.strip() for x in item.split("=", 1))
        if not tag or not serial or tag in tags or serial in serials:
            raise Err(10, f"bad or duplicate CB_DEPLOY_TARGETS entry: {item!r}")
        tags.add(tag)
        serials.add(serial)
        out.append((tag, serial))
    return out


def backup_path(version, tag):
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", version)
    return BACKUP_ROOT / safe / f"{tag}.tar"


def device_ready(serial, tag):
    p = adb(serial, ["get-state"], timeout=15)
    if p.returncode != 0 or (p.stdout or "").strip() != "device":
        raise Err(30, f"device unavailable: {tag}@{serial}")


def action_deploy():
    manifest = load_json(DIST / "manifest.json", None)
    if not isinstance(manifest, dict) or manifest.get("channel") != "dev":
        raise Err(10, "missing dist/manifest.json; run package first")
    version = os.environ.get("FRAMEWORK_VERSION", "")
    if manifest.get("frameworkVersion") != version:
        raise Err(10, "manifest frameworkVersion mismatch")
    targets = parse_targets()
    state = {"version": version, "targets": []}
    if not targets:
        write_json(STATE, state)
        log("[deploy] CB_DEPLOY_TARGETS empty, skip device deploy")
        print(json.dumps({"deployed": 0, "skipped": True}, ensure_ascii=False))
        return
    plats = {p["tag"]: p for p in manifest["platforms"]}
    for tag, serial in targets:
        p = plats.get(tag)
        if p is None:
            raise Err(10, f"unknown platform tag in CB_DEPLOY_TARGETS: {tag}")
        mid, out = p["id"], DIST / tag
        if not all((out / fn).is_file() for fn in ALL_FILES):
            raise Err(10, f"missing platform artifacts: {out}")
        device_ready(serial, tag)
        model = shell(serial, "getprop ro.product.model")
        if p.get("match") and model not in p["match"]:
            raise Err(10, f"model mismatch {tag}@{serial}: got {model}, want {p['match']}")
        existed = shell(serial, f"[ -d /data/adb/modules/{mid} ] && echo yes || echo no") == "yes"
        bpath = backup_path(version, tag)
        rec = {"tag": tag, "serial": serial, "id": mid, "had_module": existed,
               "backup": str(bpath.relative_to(PROJECT)) if existed else ""}
        state["targets"].append(rec)
        if existed:
            bpath.parent.mkdir(parents=True, exist_ok=True)
            r = adb(serial, ["exec-out", f"tar -C /data/adb/modules -cf - {mid}"],
                    text=False, timeout=60)
            if r.returncode != 0 or not r.stdout:
                raise Err(30, f"backup failed {tag}: {r.stderr.decode('utf-8', 'replace')[:120]}")
            bpath.write_bytes(r.stdout)
        write_json(STATE, state)
        shell(serial, KILL_SCRIPT)
        shell(serial, "rm -rf /data/local/tmp/cb_stage && mkdir -p /data/local/tmp/cb_stage")
        ps = adb(serial, ["push"] + [str(out / fn) for fn in ALL_FILES] + ["/data/local/tmp/cb_stage/"], timeout=60)
        if ps.returncode != 0:
            raise Err(30, f"push failed {tag}: {(ps.stderr or ps.stdout or '').strip()[:160]}")
        moddir = f"/data/adb/modules/{mid}"
        shell(serial, f"rm -rf {moddir} && mkdir -p {moddir} && cp -a /data/local/tmp/cb_stage/. {moddir}/")
        shell(serial, f"chmod 755 {moddir}/{BIN} {moddir}/service.sh {moddir}/uninstall.sh {moddir}/customize.sh; "
                      f"chmod 644 {moddir}/module.prop {moddir}/config.prop {moddir}/README.md")
        shell(serial, "rm -rf /data/local/tmp/cb_stage")
        if p.get("service") == "oneshot":
            shell(serial, f"cd {moddir} && ./{BIN} --apply", timeout=40)
        else:
            pid = shell(serial, f"cd {moddir} && (setsid ./{BIN} </dev/null >/dev/null 2>&1 &); sleep 1; pidof chargeboostd")
            if not pid:
                raise Err(30, f"daemon not running on {tag}")
        rec["deployed"] = True
        write_json(STATE, state)
        log(f"[deploy] {tag}@{serial} id={mid} service={p.get('service')} ok")
    print(json.dumps({"deployed": len(state["targets"]),
                      "targets": [t["tag"] for t in state["targets"]]}, ensure_ascii=False))




def restore_target(t, errors):
    tag, serial, mid = t["tag"], t["serial"], t["id"]
    moddir = "/data/adb/modules/" + mid
    try:
        device_ready(serial, tag)
        shell(serial, KILL_SCRIPT, check=False)
        shell(serial, f"[ -x {moddir}/{BIN} ] && (cd {moddir} && ./{BIN} --clear) || true", check=False)
        shell(serial, f"rm -rf {moddir} && mkdir -p {moddir}")
        if t.get("had_module"):
            bpath = PROJECT / t["backup"]
            if not bpath.is_file():
                raise Err(30, f"backup missing: {bpath}")
            r = adb(serial, ["exec-in", "tar -C /data/adb/modules -xf -"],
                    text=False, timeout=60, stdin=bpath.read_bytes())
            if r.returncode != 0:
                raise Err(30, f"restore failed {tag}: {r.stderr.decode('utf-8', 'replace')[:120]}")
            start_old = (
                f"cd {moddir} && if grep -q -- '--apply' service.sh 2>/dev/null; "
                f"then ./{BIN} --apply; else (setsid ./{BIN} </dev/null >/dev/null 2>&1 &); fi; true"
            )
            shell(serial, start_old, check=False)
        else:
            shell(serial, f"rm -rf {moddir}", check=False)
        shell(serial, "rm -rf /data/local/tmp/cb_stage", check=False)
        log(f"[rollback-deploy] restored {tag}@{serial} had_module={bool(t.get('had_module'))}")
    except Err as e:
        errors.append(str(e))
        log(f"[rollback-deploy] failed {tag}: {e}")


def action_rollback():
    state = load_json(STATE, None)
    if not isinstance(state, dict) or not state.get("targets"):
        log("[rollback-deploy] no deploy state, skip")
        return
    errors = []
    for t in reversed(state["targets"]):
        restore_target(t, errors)
    if errors:
        raise Err(30, "; ".join(errors))
    try:
        STATE.unlink()
    except FileNotFoundError:
        pass
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", state.get("version", ""))
    shutil.rmtree(BACKUP_ROOT / safe, ignore_errors=True)
    print(json.dumps({"restored": True}, ensure_ascii=False))


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("deploy", "rollback"):
        log("usage: deploy.py <deploy|rollback>")
        sys.exit(50)
    try:
        if sys.argv[1] == "deploy":
            action_deploy()
        else:
            action_rollback()
    except Err as e:
        log(f"error: {e}")
        sys.exit(e.code)


if __name__ == "__main__":
    main()
