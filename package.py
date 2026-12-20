#!/usr/bin/env python3
"""Charge Boost 打包器（社区版）

约定：新增机型只需在 platforms/ 放一个 for_<机型>.c 工作文件，无需改本脚本。
工作文件顶部用 #define CB_* 声明元数据，并用注释块给出默认配置和说明：

    #define CB_NAME         "Charge Boost for <机型>"
    #define CB_MODEL        "<中文机型名>"
    #define CB_MATCH        "ro.product.model 匹配串（多个用逗号）"
    #define CB_DESCRIPTION  "模块管理器里显示的描述"
    #define CB_ID           "可选，默认 charge_boost_<tag>"
    #define CB_REAPPLY_NOTE ""            /* 可选 */
    #define CB_ONESHOT      0             /* 可选：1=开机一次性执行 --apply，无常驻 */
    #define CB_RELOAD_NOTE  "下次插拔"     /* 可选 */

    /* CB_CONFIG_BEGIN
    ENABLE=1
    ...默认 config.prop 内容...
    CB_CONFIG_END */

    /* CB_NOTES_BEGIN
    ...追加到模块 README.md 的机型说明/风险声明...
    CB_NOTES_END */

版本号不写在平台文件里：由发版链版本适配器注入（package.py --assemble --version X），
模块 version 写为 v<releaseVersion>，versionCode = major*10000 + minor*100 + patch；
dev 版本号（x.y.z-dev.N）组装时使用其基线正式版（提升产物不重建，正式版哈希必须一致）。

自动生成的身份与更新信息（无需手写）：
    module id     = charge_boost_<tag>        （可用 CB_ID 覆盖，需全局唯一）
    安装包        = charge_boost_for_<tag>.zip
    update json   = update_<module id>.json
    updateJson    = https://github.com/<repo>/releases/latest/download/update_<module id>.json
    update.zipUrl = https://github.com/<repo>/releases/latest/download/charge_boost_for_<tag>.zip

子命令（发版链行为 scripts/*.sh 调用；日志一律写 stderr，stdout 仅结果数据）：
    --list                         输出平台元数据 JSON（fingerprint/build 消费）
    --print-compiler               输出探测器选中的 aarch64 编译器路径
    --compile <tag>                只编译该平台二进制 -> dist/bin/<tag>/chargeboostd
    --assemble --version V --channel CH
                                   组装全部平台模块目录、zip、update json、manifest、release-notes
    --check                        静态检查 + 以 -Werror 编译全部平台到临时目录（CI 用）

环境变量:
    CB_NDK         指定编译器（ndk-aarch64 包装或 aarch64-linux-android*-clang）
    CB_STRICT=1    编译加 -Werror
    CB_REPO        GitHub 仓库 owner/name（默认 Analytical-CN/ChargeBoost）
    CB_CHANGELOG_URL 更新日志地址（默认 jsDelivr，国内可达）
    未指定 CB_NDK 时依次找 ANDROID_NDK_HOME / ANDROID_NDK_ROOT / ANDROID_NDK_LATEST_HOME，
    再找 PATH 中的 aarch64-linux-android*-clang / ndk-aarch64。
"""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
PLAT = os.path.join(ROOT, "platforms")
SRC = os.path.join(ROOT, "src")
DIST = os.path.join(ROOT, "dist")
BIN_DIR = os.path.join(DIST, "bin")
BIN = "chargeboostd"

REPO = os.environ.get("CB_REPO", "Analytical-CN/ChargeBoost")
GH = f"https://github.com/{REPO}"
LATEST = f"{GH}/releases/latest/download"
# 国内实测 raw.githubusercontent.com 不可达；changelog 走 jsDelivr（实测 200，0.6~1.1s）
CHANGELOG_URL = os.environ.get(
    "CB_CHANGELOG_URL",
    f"https://cdn.jsdelivr.net/gh/{REPO}@main/CHANGELOG.md",
)

REQUIRED = ("NAME", "MODEL", "MATCH", "DESCRIPTION")
ZIP_FILES = (
    ("module.prop", 0o644),
    ("service.sh", 0o755),
    ("uninstall.sh", 0o755),
    ("customize.sh", 0o755),
    ("config.prop", 0o644),
    ("README.md", 0o644),
    (BIN, 0o755),
)
VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-dev\.\d+)?$")
PLACEHOLDER_RE = re.compile(r"\{\{[A-Z_]+\}\}")


def fail(msg, code=10):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def log(msg):
    print(msg, file=sys.stderr)


def parse_platform(cfile):
    """从工作文件解析 CB_* 宏、CB_CONFIG 块、CB_NOTES 块"""
    with open(cfile, encoding="utf-8") as f:
        text = f.read()
    meta = {}
    for m in re.finditer(r'^\s*#define\s+CB_([A-Z_]+)\s+(?:"([^"\n]*)"|(\d+))\s*$', text, re.M):
        meta[m.group(1)] = m.group(2) if m.group(2) is not None else m.group(3)

    def block(name):
        m = re.search(
            r"/\*\s*" + name + r"_BEGIN\s*\n(.*?)\n\s*" + name + r"_END\s*\*/",
            text,
            re.S,
        )
        return m.group(1) if m else ""

    meta["CONFIG"] = block("CB_CONFIG").strip("\n")
    meta["NOTES"] = block("CB_NOTES").strip("\n")
    return meta


def platform_meta(cfile):
    """补充自动派生的身份/更新信息并做校验"""
    tag = os.path.basename(cfile)[len("for_") : -len(".c")]
    if not re.fullmatch(r"[a-z0-9_]+", tag):
        fail(f"{os.path.basename(cfile)} 文件名 tag 只允许小写字母数字下划线")
    meta = parse_platform(cfile)
    missing = [k for k in REQUIRED if not meta.get(k)]
    if missing:
        fail(f"{os.path.basename(cfile)} 缺少元数据: {', '.join('CB_' + m for m in missing)}")
    meta.setdefault("REAPPLY_NOTE", "")
    meta.setdefault("ONESHOT", "0")
    if meta["ONESHOT"] not in ("0", "1"):
        fail(f"{os.path.basename(cfile)} CB_ONESHOT 只能是 0/1")
    meta.setdefault("RELOAD_NOTE", "下次插拔")

    slug = re.sub(r"[^a-z0-9_]+", "_", tag.lower())
    mid = meta.get("ID") or f"charge_boost_{slug}"
    if not re.fullmatch(r"charge_boost_[a-z0-9_]{1,40}", mid):
        fail(f"{os.path.basename(cfile)} 非法 module id: {mid}（需 charge_boost_ 前缀 + 小写字母数字下划线）")

    meta["TAG"] = tag
    meta["SLUG"] = slug
    meta["ID"] = mid
    meta["ZIP"] = f"charge_boost_for_{tag}.zip"
    meta["ZIP_URL"] = f"{LATEST}/{meta['ZIP']}"
    meta["UPDATE_ASSET"] = f"update_{mid}.json"
    meta["UPDATE_JSON"] = f"{LATEST}/{meta['UPDATE_ASSET']}"
    return meta


def all_platforms():
    """读取全部平台并校验 id/tag 不重复"""
    files = sorted(glob.glob(os.path.join(PLAT, "for_*.c")))
    if not files:
        fail("platforms/for_*.c 不存在")
    pairs = []
    seen_id, seen_tag = {}, set()
    for c in files:
        m = platform_meta(c)
        if m["ID"] in seen_id:
            fail(f"module id 重复: {m['ID']}（{seen_id[m['ID']]} 与 {m['TAG']}）")
        if m["TAG"] in seen_tag:
            fail(f"平台 tag 重复: {m['TAG']}")
        seen_id[m["ID"]] = m["TAG"]
        seen_tag.add(m["TAG"])
        pairs.append((c, m))
    return pairs


def repo_rel(path):
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


def find_cc():
    env = os.environ.get("CB_NDK")
    if env:
        if not os.path.exists(env):
            fail(f"CB_NDK 不存在: {env}", 20)
        return [env]
    for var in ("ANDROID_NDK_HOME", "ANDROID_NDK_ROOT", "ANDROID_NDK_LATEST_HOME"):
        ndk = os.environ.get(var)
        if not ndk or not os.path.isdir(ndk):
            continue
        cands = glob.glob(
            os.path.join(ndk, "toolchains", "llvm", "prebuilt", "*", "bin", "aarch64-linux-android*-clang")
        )
        cands = [c for c in cands if os.access(c, os.X_OK)]
        if cands:
            def api(p):
                m = re.search(r"aarch64-linux-android(\d+)-clang$", p)
                return int(m.group(1)) if m else 0

            return [max(cands, key=api)]
    for name in ("aarch64-linux-android-clang", "ndk-aarch64"):
        p = shutil.which(name)
        if p:
            return [p]
    fail("找不到 aarch64 编译器。设置 CB_NDK 或 ANDROID_NDK_HOME（需含 NDK）。", 20)
    return []


def base_version(version):
    """x.y.z 或 x.y.z-dev.N -> x.y.z（提升产物不重建，模块用正式版标识）"""
    m = VERSION_RE.fullmatch((version or "").strip())
    if not m:
        fail(f"版本号非法: {version!r}（需 major.minor.patch 或 major.minor.patch-dev.N）", 10)
    return f"{int(m.group(1))}.{int(m.group(2))}.{int(m.group(3))}"


def version_code(base):
    major, minor, patch = (int(x) for x in base.split("."))
    code = major * 10000 + minor * 100 + patch
    if code < 1 or code > 2100000000:
        fail(f"versionCode 越界: {code}（检查 major/minor/patch 位数）", 10)
    return code


def render(text, meta):
    for k, v in meta.items():
        text = text.replace("{{" + k + "}}", str(v))
    return text


def compile_one(cfile, meta, outbin, strict):
    """编译单个平台二进制到 outbin（原子替换）。失败退出码 10，缺编译器 20。"""
    cc = find_cc()
    os.makedirs(os.path.dirname(outbin), exist_ok=True)
    tmp = outbin + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    cmd = cc + ["-O2", "-s", "-Wall", "-Wextra"]
    if strict:
        cmd.append("-Werror")
    cmd += ["-I" + SRC, os.path.join(SRC, "chargeboostd.c"), cfile, "-o", tmp]
    log(f"[compile] {meta['TAG']} ({' '.join(cc)})")
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.stderr:
        sys.stderr.write(p.stderr)
    if p.returncode != 0:
        if os.path.exists(tmp):
            os.remove(tmp)
        fail(f"编译失败: {meta['TAG']} (rc={p.returncode})", 10)
    os.chmod(tmp, 0o755)
    os.replace(tmp, outbin)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_zip(zip_path, outdir):
    """确定性 zip：固定时间戳/属性，同输入同字节。"""
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for fn, mode in ZIP_FILES:
            fp = os.path.join(outdir, fn)
            if not os.path.exists(fp):
                fail(f"打包缺文件: {fp}")
            with open(fp, "rb") as f:
                data = f.read()
            zi = zipfile.ZipInfo(fn, date_time=(1980, 1, 1, 0, 0, 0))
            zi.create_system = 3
            zi.external_attr = (mode & 0xFFFF) << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, data)


def assemble_one(cfile, meta, version, channel):
    """组装单平台目录 + zip + update json；返回资产条目与平台条目。"""
    base = base_version(version)
    module_version = f"v{base}"
    code = version_code(base)
    tag = meta["TAG"]
    binary = os.path.join(BIN_DIR, tag, BIN)
    if not os.path.exists(binary):
        fail(f"缺少预编译二进制 {repo_rel(binary)}，请先执行 build 行为", 10)

    out = os.path.join(DIST, tag)
    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(out)
    shutil.copyfile(binary, os.path.join(out, BIN))
    os.chmod(os.path.join(out, BIN), 0o755)

    # module.prop
    with open(os.path.join(out, "module.prop"), "w", encoding="utf-8") as f:
        f.write(f"id={meta['ID']}\n")
        f.write(f"name={meta['NAME']}\n")
        f.write(f"version={module_version}\n")
        f.write(f"versionCode={code}\n")
        f.write("author=Analytical-CN\n")
        f.write(f"description={meta['DESCRIPTION']}\n")
        f.write(f"updateJson={meta['UPDATE_JSON']}\n")

    # 模板生成 service.sh / uninstall.sh / README.md
    for name, mode in (("service.sh", 0o755), ("uninstall.sh", 0o755), ("README.md", 0o644)):
        tpl = name + ".in"
        if name == "service.sh" and meta["ONESHOT"] == "1":
            tpl = "service_oneshot.sh.in"
        with open(os.path.join(SRC, tpl), encoding="utf-8") as f:
            txt = render(f.read(), meta)
        if PLACEHOLDER_RE.search(txt):
            fail(f"模板占位符未替换: {tpl} -> {PLACEHOLDER_RE.search(txt).group(0)}")
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            f.write(txt)
        os.chmod(os.path.join(out, name), mode)

    # customize.sh：安装时校验机型（MATCH 转为 case 模式）
    customize_meta = dict(meta)
    customize_meta["MATCH"] = "|".join(x.strip() for x in meta["MATCH"].split(",") if x.strip())
    with open(os.path.join(SRC, "customize.sh.in"), encoding="utf-8") as f:
        customize = render(f.read(), customize_meta)
    if PLACEHOLDER_RE.search(customize):
        fail("customize.sh 占位符未替换")
    with open(os.path.join(out, "customize.sh"), "w", encoding="utf-8") as f:
        f.write(customize)
    os.chmod(os.path.join(out, "customize.sh"), 0o755)

    # config.prop
    cfg = meta["CONFIG"] or "# Charge Boost 配置\nENABLE=1\n"
    with open(os.path.join(out, "config.prop"), "w", encoding="utf-8") as f:
        f.write(cfg + "\n")

    # zip
    zip_path = os.path.join(DIST, meta["ZIP"])
    _write_zip(zip_path, out)

    # update json（Release 资产，updateJson 直链指向它）
    update_obj = {
        "version": module_version,
        "versionCode": code,
        "zipUrl": meta["ZIP_URL"],
        "changelog": CHANGELOG_URL,
    }
    if not update_obj["zipUrl"].endswith("/" + meta["ZIP"]):
        fail(f"内部错误: zipUrl 与包名不一致 {meta['ZIP']}")
    upd_path = os.path.join(DIST, meta["UPDATE_ASSET"])
    with open(upd_path, "w", encoding="utf-8") as f:
        json.dump(update_obj, f, ensure_ascii=False, indent=2)
        f.write("\n")

    assets = [
        {"name": meta["ZIP"], "sha256": _sha256(zip_path), "size": os.path.getsize(zip_path)},
        {"name": meta["UPDATE_ASSET"], "sha256": _sha256(upd_path), "size": os.path.getsize(upd_path)},
    ]
    platform = {
        "tag": tag,
        "id": meta["ID"],
        "name": meta["NAME"],
        "model": meta["MODEL"],
        "match": [x.strip() for x in meta["MATCH"].split(",") if x.strip()],
        "zip": meta["ZIP"],
        "updateAsset": meta["UPDATE_ASSET"],
        "service": "oneshot" if meta["ONESHOT"] == "1" else "daemon",
        "moduleVersion": module_version,
        "versionCode": code,
    }
    log(f"[package] {tag}: {meta['ZIP']} + {meta['UPDATE_ASSET']} ({module_version}, code={code})")
    return assets, platform


def release_notes(platforms, base):
    module_version = f"v{base}"
    lines = [
        f"## Charge Boost {module_version} 按机型选择安装包",
        "",
        "同一个 Release 挂全部机型的包，**不是二选一的分支**；按 `ro.product.model` 选对应 zip。",
        "装好后模块的 `updateJson` 按机型独立（`update_<id>.json`），只会在自己机型的包之间更新，",
        "装错包也会被 `customize.sh` 的机型校验拦住。本版模块 `versionCode`：" + str(version_code(base)) + "。",
        "",
        "| 机型 | `ro.product.model` | 模块 ID | 安装包（latest 直链） |",
        "|---|---|---|---|",
    ]
    for m in platforms:
        lines.append(
            f"| {m['model']} | `{','.join(m['match'])}` | `{m['id']}` | "
            f"[{m['zip']}]({LATEST}/{m['zip']}) |"
        )
    lines += [
        "",
        "### 更新",
        "",
        "- 已安装用户：模块管理器检查更新即可，各自 `module.prop` 的 `updateJson` → `update_<id>.json` → 本机型 zip",
        "- 旧模块 id（`charge_boost`）已废弃：请先卸载旧模块再装本版对应机型包",
        "- 风险：绕过厂商温控/限流，详见各包 README",
    ]
    return "\n".join(lines) + "\n"


def assemble(version, channel):
    pairs = all_platforms()
    base = base_version(version)
    # 清理上一轮产物（保留 dist/bin、dist/fingerprint.json）
    for pat in ("charge_boost_for_*.zip", "update_*.json"):
        for p in glob.glob(os.path.join(DIST, pat)):
            os.remove(p)
    for name in ("manifest.json", "release-notes.md", "dev-verified.json", "assets-verified.json"):
        p = os.path.join(DIST, name)
        if os.path.exists(p):
            os.remove(p)

    assets, platforms = [], []
    for cfile, meta in pairs:
        a, p = assemble_one(cfile, meta, version, channel)
        assets.extend(a)
        platforms.append(p)

    manifest = {
        "schema": 1,
        "channel": channel,
        "frameworkVersion": version,
        "releaseVersion": base,
        "moduleVersion": f"v{base}",
        "versionCode": version_code(base),
        "assets": assets,
        "platforms": platforms,
    }
    manifest_path = os.path.join(DIST, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write("\n")
    with open(os.path.join(DIST, "release-notes.md"), "w", encoding="utf-8") as f:
        f.write(release_notes(platforms, base))
    log(f"[package] manifest: {len(assets)} assets, {len(platforms)} platforms")


def check_all():
    """CI/自检：静态元数据 + 严格编译到临时目录，不写 dist。"""
    pairs = all_platforms()
    strict = os.environ.get("CB_STRICT", "1") != "0"
    with tempfile.TemporaryDirectory(prefix="chargeboost-check-") as td:
        for cfile, meta in pairs:
            compile_one(cfile, meta, os.path.join(td, meta["TAG"], BIN), strict)
        # 模板占位符渲染检查（不落 dist）
        base = "0.0.0"
        for _, meta in pairs:
            for name in ("README.md.in", "service.sh.in", "uninstall.sh.in", "customize.sh.in"):
                with open(os.path.join(SRC, name), encoding="utf-8") as f:
                    txt = f.read()
                if name == "customize.sh.in":
                    m2 = dict(meta)
                    m2["MATCH"] = "|".join(meta["MATCH"].split(","))
                    txt = render(txt, m2)
                else:
                    txt = render(txt, meta)
                if PLACEHOLDER_RE.search(txt):
                    fail(f"模板占位符未替换: {name} -> {PLACEHOLDER_RE.search(txt).group(0)}")
            if meta.get("ONESHOT") == "1":
                with open(os.path.join(SRC, "service_oneshot.sh.in"), encoding="utf-8") as f:
                    if PLACEHOLDER_RE.search(render(f.read(), meta)):
                        fail("service_oneshot.sh.in 占位符未替换")
        log(f"[check] ok: {len(pairs)} platforms, strict={strict}, base_version={base}")


def main():
    args = sys.argv[1:]
    if "--list" in args:
        pairs = all_platforms()
        out = []
        for _, m in pairs:
            out.append({
                "tag": m["TAG"], "id": m["ID"], "name": m["NAME"], "model": m["MODEL"],
                "match": m["MATCH"], "zip": m["ZIP"], "updateJson": m["UPDATE_JSON"],
                "service": "oneshot" if m["ONESHOT"] == "1" else "daemon",
            })
        print(json.dumps(out, ensure_ascii=False))
        return
    if "--print-compiler" in args:
        print(find_cc()[0])
        return
    if "--compile" in args:
        i = args.index("--compile")
        if i + 1 >= len(args):
            fail("--compile 需要平台 tag", 10)
        tag = args[i + 1]
        pairs = [p for p in all_platforms() if p[1]["TAG"] == tag]
        if not pairs:
            fail(f"未知平台 tag: {tag}", 10)
        cfile, meta = pairs[0]
        compile_one(cfile, meta, os.path.join(BIN_DIR, tag, BIN), os.environ.get("CB_STRICT") == "1")
        return
    if "--assemble" in args:
        def opt(name):
            if name not in args:
                fail(f"--assemble 缺少 {name}", 10)
            i = args.index(name)
            if i + 1 >= len(args):
                fail(f"{name} 缺少值", 10)
            return args[i + 1]

        assemble(opt("--version"), opt("--channel"))
        return
    if "--check" in args:
        check_all()
        return
    fail("用法: package.py --list | --print-compiler | --compile <tag> | "
         "--assemble --version V --channel CH | --check", 10)


if __name__ == "__main__":
    main()
