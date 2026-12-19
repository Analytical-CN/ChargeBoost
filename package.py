#!/usr/bin/env python3
"""Charge Boost 打包器（社区版）

约定：新增机型只需在 platforms/ 放一个 for_<机型>.c 工作文件，无需改本脚本。
工作文件顶部用 #define CB_* 声明元数据，并用注释块给出默认配置和说明：

    #define CB_NAME         "Charge Boost for <机型>"
    #define CB_MODEL        "<中文机型名>"
    #define CB_MATCH        "ro.product.model 匹配串（多个用逗号）"
    #define CB_VERSION      "v1.0.0"
    #define CB_VERSION_CODE 1
    #define CB_DESCRIPTION  "模块管理器里显示的描述"
    #define CB_REAPPLY_NOTE ""            /* 可选 */

    /* CB_CONFIG_BEGIN
    ENABLE=1
    ...默认 config.prop 内容...
    CB_CONFIG_END */

    /* CB_NOTES_BEGIN
    ...追加到模块 README.md 的机型说明/风险声明...
    CB_NOTES_END */

自动生成的身份与更新信息（无需手写）：
    module id     = charge_boost_<tag>        （可用 CB_ID 覆盖，需全局唯一）
    安装包        = charge_boost_for_<tag>.zip
    update json   = update_<module id>.json，同时输出到 dist/，由 CI 作为 Release 资产上传
    updateJson    = https://github.com/<repo>/releases/latest/download/update_<module id>.json  （不走 raw.githubusercontent.com）
    update.zipUrl = https://github.com/<repo>/releases/latest/download/charge_boost_for_<tag>.zip

用法:
    ./build.sh                  # 构建 platforms/for_*.c 全部机型 -> dist/
    ./build.sh honor_gtpro      # 只构建指定机型（tag 包含匹配）
    python3 package.py --list            # 输出 JSON: [{tag,id,name,model,zip,updateJson}...]
    python3 package.py --release-notes   # 输出 Release 正文（机型 ↔ 包对照表，CI 用）
环境变量:
    CB_NDK      指定编译器（如 .../ndk-aarch64 或 aarch64-linux-android34-clang）
    CB_STRICT=1 编译加 -Werror
    CB_REPO     GitHub 仓库 owner/name（默认 Analytical-CN/ChargeBoost）
    未指定 CB_NDK 时依次找 ANDROID_NDK_HOME / ANDROID_NDK_ROOT / ANDROID_NDK_LATEST_HOME，
    再找 PATH 中的 aarch64-linux-android*-clang / ndk-aarch64。
"""
import os, sys, glob, json, re, shutil, subprocess, zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
PLAT = os.path.join(ROOT, "platforms")
SRC = os.path.join(ROOT, "src")
DIST = os.path.join(ROOT, "dist")
BIN = "chargeboostd"
REPO = os.environ.get("CB_REPO", "Analytical-CN/ChargeBoost")
GH = f"https://github.com/{REPO}"
LATEST = f"{GH}/releases/latest/download"
# 国内实测 raw.githubusercontent.com 不可达；changelog 走 jsDelivr（实测 200，0.6~1.1s）
CHANGELOG_URL = f"https://cdn.jsdelivr.net/gh/{REPO}@main/CHANGELOG.md"

REQUIRED = ("NAME", "MODEL", "MATCH", "DESCRIPTION")


def parse_platform(cfile):
    """从工作文件解析 CB_* 宏、CB_CONFIG 块、CB_NOTES 块"""
    text = open(cfile, encoding="utf-8").read()
    meta = {}
    for m in re.finditer(r'^\s*#define\s+CB_([A-Z_]+)\s+(?:"([^"\n]*)"|(\d+))\s*$', text, re.M):
        key = m.group(1)
        meta[key] = m.group(2) if m.group(2) is not None else m.group(3)

    def block(name):
        m = re.search(r'/\*\s*' + name + r'_BEGIN\s*\n(.*?)\n\s*' + name + r'_END\s*\*/', text, re.S)
        return m.group(1) if m else ""

    meta["CONFIG"] = block("CB_CONFIG").strip("\n")
    meta["NOTES"] = block("CB_NOTES").strip("\n")
    return meta


def platform_meta(cfile):
    """补充自动派生的身份/更新信息并做校验"""
    tag = os.path.basename(cfile)[len("for_"):-len(".c")]
    meta = parse_platform(cfile)
    missing = [k for k in REQUIRED if not meta.get(k)]
    if missing:
        sys.exit(f"error: {os.path.basename(cfile)} 缺少元数据: {', '.join('CB_' + m for m in missing)}")
    meta.setdefault("VERSION", "v1.0.0")
    meta.setdefault("VERSION_CODE", "1")
    meta.setdefault("REAPPLY_NOTE", "")

    slug = re.sub(r'[^a-z0-9_]+', '_', tag.lower())
    mid = meta.get("ID") or f"charge_boost_{slug}"
    if not re.fullmatch(r'charge_boost_[a-z0-9_]{1,40}', mid):
        sys.exit(f"error: {os.path.basename(cfile)} 非法 module id: {mid}（需 charge_boost_ 前缀 + 小写字母数字下划线）")
    if not str(meta["VERSION_CODE"]).isdigit():
        sys.exit(f"error: {os.path.basename(cfile)} CB_VERSION_CODE 必须是整数")
    if not str(meta["VERSION"]).startswith("v"):
        sys.exit(f"error: {os.path.basename(cfile)} CB_VERSION 需以 v 开头（如 v1.0.0）")

    meta["TAG"] = tag
    meta["ID"] = mid
    meta["ZIP"] = f"charge_boost_for_{tag}.zip"
    meta["ZIP_URL"] = f"{LATEST}/{meta['ZIP']}"
    meta["UPDATE_ASSET"] = f"update_{mid}.json"
    meta["UPDATE_JSON"] = f"{LATEST}/{meta['UPDATE_ASSET']}"
    return meta


def all_platforms():
    """读取全部平台并校验 id 不重复"""
    files = sorted(glob.glob(os.path.join(PLAT, "for_*.c")))
    metas = [platform_meta(c) for c in files]
    seen = {}
    for m in metas:
        if m["ID"] in seen:
            sys.exit(f"error: module id 重复: {m['ID']}（{seen[m['ID']]} 与 {m['TAG']}）")
        seen[m["ID"]] = m["TAG"]
    return list(zip(files, metas))


def find_cc():
    env = os.environ.get("CB_NDK")
    if env:
        return [env]
    for var in ("ANDROID_NDK_HOME", "ANDROID_NDK_ROOT", "ANDROID_NDK_LATEST_HOME"):
        ndk = os.environ.get(var)
        if not ndk or not os.path.isdir(ndk):
            continue
        cands = glob.glob(os.path.join(
            ndk, "toolchains", "llvm", "prebuilt", "*", "bin", "aarch64-linux-android*-clang"))
        cands = [c for c in cands if os.access(c, os.X_OK)]
        if cands:
            def api(p):
                m = re.search(r'aarch64-linux-android(\d+)-clang$', p)
                return int(m.group(1)) if m else 0
            return [max(cands, key=api)]
    for name in ("aarch64-linux-android-clang", "ndk-aarch64"):
        p = shutil.which(name)
        if p:
            return [p]
    sys.exit("error: 找不到 aarch64 编译器。设置 CB_NDK 或 ANDROID_NDK_HOME（需含 NDK）。")


def render(text, meta):
    for k, v in meta.items():
        text = text.replace("{{" + k + "}}", str(v))
    return text


def build_one(cfile, meta):
    tag = meta["TAG"]
    out = os.path.join(DIST, tag)
    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(out)

    # 1) 编译: 公共骨架 + 本机型工作文件
    cc = find_cc()
    cmd = cc + ["-O2", "-s", "-Wall", "-Wextra", "-I" + SRC,
                os.path.join(SRC, "chargeboostd.c"), cfile, "-o", os.path.join(out, BIN)]
    if os.environ.get("CB_STRICT") == "1":
        cmd.insert(2, "-Werror")
    print(f"[build] {tag}  id={meta['ID']}  ({' '.join(cc)})")
    subprocess.run(cmd, check=True)

    # 2) module.prop（id / updateJson 全部自动生成）
    with open(os.path.join(out, "module.prop"), "w", encoding="utf-8") as f:
        f.write(f"id={meta['ID']}\n")
        f.write(f"name={meta['NAME']}\n")
        f.write(f"version={meta['VERSION']}\n")
        f.write(f"versionCode={meta['VERSION_CODE']}\n")
        f.write("author=Analytical_CN\n")
        f.write(f"description={meta['DESCRIPTION']}\n")
        f.write(f"updateJson={meta['UPDATE_JSON']}\n")

    # 3) 模板生成 service.sh / uninstall.sh / README.md / customize.sh
    for name, mode in (("service.sh", 0o755), ("uninstall.sh", 0o755), ("README.md", 0o644)):
        src = os.path.join(SRC, name + ".in")
        txt = render(open(src, encoding="utf-8").read(), meta)
        dst = os.path.join(out, name)
        with open(dst, "w", encoding="utf-8") as f:
            f.write(txt)
        os.chmod(dst, mode)

    # customize.sh: 安装时校验机型（保守起见，兼容性未验证前不改这段判定逻辑）
    render_meta = dict(meta)
    render_meta["MATCH"] = "|".join(x.strip() for x in meta["MATCH"].split(",") if x.strip())
    customize = render(open(os.path.join(SRC, "customize.sh.in"), encoding="utf-8").read(), render_meta)
    with open(os.path.join(out, "customize.sh"), "w", encoding="utf-8") as f:
        f.write(customize)
    os.chmod(os.path.join(out, "customize.sh"), 0o755)

    # 4) 默认 config.prop（工作文件 CB_CONFIG 块，缺省给最小内容）
    cfg = meta["CONFIG"] or "# Charge Boost 配置\nENABLE=1\n"
    with open(os.path.join(out, "config.prop"), "w", encoding="utf-8") as f:
        f.write(cfg + "\n")
    os.chmod(os.path.join(out, BIN), 0o755)

    # 5) zip
    zip_path = os.path.join(DIST, meta["ZIP"])
    files = ("module.prop", "service.sh", "uninstall.sh", "customize.sh", "config.prop", "README.md", BIN)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for fn in files:
            fp = os.path.join(out, fn)
            if os.path.exists(fp):
                z.write(fp, fn)

    # 6) 本机型的 update json（Release 资产，updateJson 直链指向它）
    upd_path = os.path.join(DIST, meta["UPDATE_ASSET"])
    update_obj = {
        "version": meta["VERSION"],
        "versionCode": int(meta["VERSION_CODE"]),
        "zipUrl": meta["ZIP_URL"],
        "changelog": CHANGELOG_URL,
    }
    with open(upd_path, "w", encoding="utf-8") as f:
        json.dump(update_obj, f, ensure_ascii=False, indent=2)
        f.write("\n")
    # 校验：update json 的 zipUrl 必须指向本机型 zip
    assert update_obj["zipUrl"].endswith("/" + meta["ZIP"])
    print(f"[ok] {zip_path} + {upd_path}")


def release_notes(metas):
    lines = [
        "## 按机型选择安装包",
        "",
        "同一个 Release 挂全部机型的包，**不是二选一的分支**；按 `ro.product.model` 选对应 zip。",
        "装好后模块的 `updateJson` 按机型独立（`update_<id>.json`），只会在自己机型的包之间更新，装错包也会被 `customize.sh` 校验拦住。",
        "",
        "| 机型 | `ro.product.model` | 模块 ID | 安装包（latest 直链） |",
        "|---|---|---|---|",
    ]
    for m in metas:
        lines.append(
            f"| {m['MODEL']} | `{m['MATCH']}` | `{m['ID']}` | [{m['ZIP']}]({m['ZIP_URL']}) |")
    lines += [
        "",
        "### 更新",
        "",
        "- 已安装用户：模块管理器检查更新即可，读取各自 `module.prop` 的 `updateJson` → `update_<id>.json` → 本机型 zip",
        "- 旧模块 id（`charge_boost`）已废弃：请先卸载旧模块再装本版对应机型包",
        "- 风险：绕过厂商温控/限流，详见各包 README",
    ]
    return "\n".join(lines)


def main():
    pairs = all_platforms()
    if not pairs:
        sys.exit("error: platforms/for_*.c 不存在")
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if "--list" in sys.argv:
        print(json.dumps([{"tag": m["TAG"], "id": m["ID"], "name": m["NAME"], "model": m["MODEL"],
                           "match": m["MATCH"], "zip": m["ZIP"], "updateJson": m["UPDATE_JSON"]}
                          for _, m in pairs], ensure_ascii=False))
        return
    if "--release-notes" in sys.argv:
        print(release_notes([m for _, m in pairs]))
        return
    if args:
        pairs = [(c, m) for c, m in pairs if any(a in c for a in args)]
    os.makedirs(DIST, exist_ok=True)
    for c, m in pairs:
        build_one(c, m)


if __name__ == "__main__":
    main()
