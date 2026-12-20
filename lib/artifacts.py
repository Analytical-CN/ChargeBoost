#!/usr/bin/env python3
"""verify（dev）与 verify-provenance（release）行为实现。

verify: 校验产物完整性（zip/manifest/update json/二进制 ELF/设备部署），
        写 dist/dev-verified.json（公开版追溯依据）。
verify-provenance: 发布前校验待发布产物哈希与 dev 验证记录一致，否则拒绝（§2/§8）。
退出码：10 校验失败/前置不满足，20 环境缺工具，30 远端设备错误，50 内部。
"""
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import zipfile
from pathlib import Path

PROJECT = Path(os.environ.get("FRAMEWORK_PROJECT", ".")).resolve()
DIST = PROJECT / "dist"
BIN = "chargeboostd"
ZIP_FILES = ("module.prop", "service.sh", "uninstall.sh", "customize.sh",
             "config.prop", "README.md", BIN)
VER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-dev\.(\d+))?$")


class Err(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def log(msg):
    print(msg, file=sys.stderr)


def fail(msg, code=10):
    raise Err(code, msg)


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        fail(f"读取 {p} 失败: {e}", 50)


def base_version(v):
    m = VER_RE.fullmatch(v or "")
    if not m:
        fail(f"版本号非法: {v!r}", 10)
    return f"{int(m.group(1))}.{int(m.group(2))}.{int(m.group(3))}"


def version_code(base):
    a, b, c = (int(x) for x in base.split("."))
    code = a * 10000 + b * 100 + c
    if code < 1 or code > 2100000000:
        fail(f"versionCode 越界: {code}", 10)
    return code


def git_head():
    p = subprocess.run(["git", "-C", str(PROJECT), "rev-parse", "HEAD"],
                       capture_output=True, text=True)
    if p.returncode != 0:
        fail(f"无法读取 HEAD: {p.stderr.strip()}", 50)
    return p.stdout.strip()


def check_manifest(manifest, *, expect_channel):
    if not isinstance(manifest, dict) or manifest.get("schema") != 1:
        fail("manifest.json 缺失或 schema 不匹配", 10)
    if manifest.get("channel") != expect_channel:
        fail(f"manifest channel={manifest.get('channel')}，期望 {expect_channel}", 10)
    ver = os.environ.get("FRAMEWORK_VERSION", "")
    base = base_version(ver)
    if "-dev." in ver:
        if manifest.get("frameworkVersion") != ver:
            fail(f"manifest frameworkVersion={manifest.get('frameworkVersion')} ≠ {ver}", 10)
    else:
        # release 溯源场景：manifest 是 dev 产物，版本应为 <release>-dev.N
        if not re.fullmatch(re.escape(base) + r"-dev\.\d+",
                            str(manifest.get("frameworkVersion", ""))):
            fail(f"manifest frameworkVersion 非法: {manifest.get('frameworkVersion')}", 10)
    if manifest.get("releaseVersion") != base:
        fail(f"manifest releaseVersion={manifest.get('releaseVersion')} ≠ {base}", 10)
    if manifest.get("moduleVersion") != f"v{base}":
        fail("manifest moduleVersion 不一致", 10)
    if manifest.get("versionCode") != version_code(base):
        fail("manifest versionCode 不一致", 10)
    plats = manifest.get("platforms")
    assets = manifest.get("assets")
    if not isinstance(plats, list) or not plats or not isinstance(assets, list):
        fail("manifest platforms/assets 为空", 10)
    if len({p.get("id") for p in plats}) != len(plats):
        fail("manifest 平台 id 重复", 10)
    expected_names = []
    for p in plats:
        expected_names += [p.get("zip"), p.get("updateAsset")]
    got_names = [a.get("name") for a in assets]
    if sorted(expected_names) != sorted(got_names):
        fail("manifest assets 与平台清单不一致", 10)
    return base


def check_assets_on_disk(manifest):
    found = set()
    for a in manifest["assets"]:
        name = a["name"]
        if "/" in name or "\\" in name or name in ("", ".", ".."):
            fail(f"非法资产名: {name!r}", 10)
        p = DIST / name
        if not p.is_file():
            fail(f"缺少产物文件: {p}", 10)
        size = p.stat().st_size
        digest = sha256_file(p)
        if size != a["size"] or digest != a["sha256"]:
            fail(f"产物哈希不一致 {name}: disk={digest}/{size} manifest={a['sha256']}/{a['size']}", 10)
        found.add(name)
    # dist 下不应有 manifest 之外的旧包/旧清单（防止 Release 误传）
    import glob
    stale = []
    for pat in ("charge_boost_for_*.zip", "update_*.json"):
        for fp in glob.glob(str(DIST / pat)):
            if os.path.basename(fp) not in found:
                stale.append(os.path.basename(fp))
    if stale:
        fail(f"dist 存在 manifest 之外的旧产物: {stale}（重跑 package）", 10)


def parse_prop(text):
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def check_platforms(manifest, base):
    exp_ver = f"v{base}"
    exp_code = version_code(base)
    for p in manifest["platforms"]:
        tag = p["tag"]
        out = DIST / tag
        if not out.is_dir():
            fail(f"缺少平台目录 {out}", 10)
        zip_path = DIST / p["zip"]
        try:
            with zipfile.ZipFile(zip_path) as z:
                names = set(z.namelist())
                if names != set(ZIP_FILES):
                    fail(f"{p['zip']} 内容不符: {sorted(names)}", 10)
                for fn in ZIP_FILES:
                    disk = out / fn
                    if not disk.is_file():
                        fail(f"{tag} 目录缺文件 {fn}", 10)
                    if z.read(fn) != disk.read_bytes():
                        fail(f"{tag} zip 与目录文件不一致: {fn}", 10)
        except zipfile.BadZipFile as e:
            fail(f"zip 损坏 {zip_path}: {e}", 10)
        prop = parse_prop((out / "module.prop").read_text(encoding="utf-8"))
        if prop.get("id") != p["id"] or prop.get("version") != exp_ver \
                or prop.get("versionCode") != str(exp_code):
            fail(f"{tag} module.prop 与本版不一致: id={prop.get('id')} version={prop.get('version')}", 10)
        upd = load_json(DIST / p["updateAsset"], None)
        if not isinstance(upd, dict) or upd.get("version") != exp_ver \
                or upd.get("versionCode") != exp_code \
                or not str(upd.get("zipUrl", "")).endswith("/" + p["zip"]) \
                or not upd.get("changelog"):
            fail(f"{tag} {p['updateAsset']} 内容不一致", 10)
        if prop.get("updateJson", "").split("/")[-1] != p["updateAsset"]:
            fail(f"{tag} updateJson 指向 {prop.get('updateJson')}，应为 {p['updateAsset']}", 10)
        elf = (out / BIN).read_bytes()[:20]
        if len(elf) < 20 or elf[:4] != b"\x7fELF" or elf[4] != 2 or elf[5] != 1:
            fail(f"{tag} 二进制不是 64-bit little-endian ELF", 10)
        if struct.unpack_from("<H", elf, 18)[0] != 183:
            fail(f"{tag} 二进制不是 AArch64 (e_machine != 183)", 10)
    notes = DIST / "release-notes.md"
    if not notes.is_file() or notes.stat().st_size == 0:
        fail("缺少 dist/release-notes.md", 10)
    log(f"[verify] artifacts ok: {len(manifest['platforms'])} platforms, {len(manifest['assets'])} assets")


def adb_run(serial, args, timeout=25):
    adb = os.environ.get("CB_ADB", "adb")
    if shutil.which(adb) is None and not os.path.isfile(adb):
        fail(f"找不到 adb: {adb}", 20)
    cmd = [adb] + (["-s", serial] if serial else []) + args
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        fail(f"adb 超时: {' '.join(cmd)}", 30)
    except OSError as e:
        fail(f"无法执行 adb: {e}", 20)
    return p


def check_deployed(manifest):
    state = load_json(PROJECT / ".framework" / "deploy-active.json", None)
    if not isinstance(state, dict) or not state.get("targets"):
        log("[verify] 未配置真机部署（CB_DEPLOY_TARGETS 为空），跳过设备校验")
        return []
    p_by_tag = {p["tag"]: p for p in manifest["platforms"]}
    deployed = []
    for t in state["targets"]:
        tag, serial, mid = t.get("tag"), t.get("serial"), t.get("id")
        if tag not in p_by_tag:
            fail(f"部署记录含未知平台 {tag}", 10)
        p = p_by_tag[tag]
        if adb_run(serial, ["get-state"]).stdout.strip() != "device":
            fail(f"设备离线: {tag}@{serial}", 30)
        out = DIST / tag
        for fn in ZIP_FILES:
            r = adb_run(serial, ["shell", f"sha256sum /data/adb/modules/{mid}/{fn}"])
            if r.returncode != 0 or not r.stdout.strip():
                fail(f"设备 {tag} 缺模块文件 {fn}", 30)
            remote = r.stdout.strip().split()[0]
            if remote != sha256_file(out / fn):
                fail(f"设备 {tag} 文件哈希不一致: {fn}", 30)
        if p.get("service") == "daemon":
            r = adb_run(serial, ["shell", "pidof chargeboostd"])
            if r.returncode != 0 or not r.stdout.strip():
                fail(f"设备 {tag} 守护进程未运行", 30)
        deployed.append(tag)
    log(f"[verify] device ok: {deployed}")
    return deployed


def action_verify():
    if os.environ.get("FRAMEWORK_CHANNEL") != "dev":
        fail("verify 仅用于 dev 通道", 10)
    ver = os.environ.get("FRAMEWORK_VERSION", "")
    manifest = load_json(DIST / "manifest.json", None)
    base = check_manifest(manifest, expect_channel="dev")
    check_assets_on_disk(manifest)
    check_platforms(manifest, base)
    deployed = check_deployed(manifest)
    head = git_head()
    record = {
        "channel": "dev",
        "frameworkVersion": ver,
        "releaseVersion": base,
        "versionCode": version_code(base),
        "commit": head,
        "manifestSha256": sha256_file(DIST / "manifest.json"),
        "assets": manifest["assets"],
        "platforms": [p["tag"] for p in manifest["platforms"]],
        "deployed": deployed,
        "verifiedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    (DIST / "dev-verified.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log(f"[verify] recorded dist/dev-verified.json commit={head[:12]} deployed={deployed}")
    print(json.dumps({"verified": True, "assets": len(manifest["assets"]),
                      "deployed": len(deployed)}, ensure_ascii=False))


def action_provenance():
    if os.environ.get("FRAMEWORK_CHANNEL") != "release":
        fail("verify-provenance 仅用于 release 通道", 10)
    ver = os.environ.get("FRAMEWORK_VERSION", "")
    if "-dev." in ver:
        fail(f"release 版本不得带 dev 后缀: {ver}", 10)
    manifest = load_json(DIST / "manifest.json", None)
    base = check_manifest(manifest, expect_channel="dev")
    if base != ver:
        fail(f"待发布版本 {ver} 与 dev 产物 releaseVersion {base} 不一致", 10)
    rec = load_json(DIST / "dev-verified.json", None)
    if not isinstance(rec, dict) or rec.get("channel") != "dev":
        fail("无 dev 验证记录（dist/dev-verified.json），拒绝发布；先跑 release.sh", 10)
    if rec.get("releaseVersion") != base or rec.get("versionCode") != manifest["versionCode"]:
        fail("dev 验证记录的版本/versionCode 与待发布产物不一致", 10)
    if rec.get("assets") != manifest["assets"]:
        fail("待发布产物与 dev 验证记录哈希不一致（产物被改动或不是同一批），拒绝发布", 10)
    if not re.fullmatch(re.escape(base) + r"-dev\.\d+", str(rec.get("frameworkVersion", ""))):
        fail("dev 验证记录 frameworkVersion 非法", 10)
    if rec.get("frameworkVersion") != manifest.get("frameworkVersion"):
        fail("manifest 与 dev 验证记录不是同一次 dev 构建", 10)
    if rec.get("manifestSha256") != sha256_file(DIST / "manifest.json"):
        fail("manifest.json 与 dev 验证记录哈希不一致", 10)
    head = git_head()
    if rec.get("commit") != head:
        fail(f"HEAD {head[:12]} 与 dev 验证提交 {str(rec.get('commit'))[:12]} 不一致，"
             "拒绝发布（请重跑 release.sh 验证当前提交）", 10)
    # 再次确认磁盘文件未被替换
    check_assets_on_disk(manifest)
    log(f"[provenance] ok: {base} commit={head[:12]} assets={len(manifest['assets'])}")
    print(json.dumps({"provenance": True, "version": ver, "commit": head}, ensure_ascii=False))


ACTIONS = {"verify": action_verify, "provenance": action_provenance}


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ACTIONS:
        log("用法: artifacts.py <verify|provenance>")
        sys.exit(50)
    try:
        ACTIONS[sys.argv[1]]()
    except Err as e:
        log(f"error: {e}")
        sys.exit(e.code)


if __name__ == "__main__":
    main()
