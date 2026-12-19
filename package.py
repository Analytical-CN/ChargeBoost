#!/usr/bin/env python3
"""Charge Boost 打包器（社区版）

约定：新增机型只需在 platforms/ 放一个 for_<机型>.c 工作文件，无需改本脚本。
工作文件顶部用 #define CB_* 声明元数据，并用注释块给出默认配置和说明：

    #define CB_NAME         "Charge Boost for <机型>"
    #define CB_MODEL        "<中文机型名>"
    #define CB_MATCH        "ro.product.model 匹配串（多个用逗号）"
    #define CB_VERSION      "v1.0"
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

用法:
    ./build.sh                  # 构建 platforms/for_*.c 全部机型 -> dist/
    ./build.sh honor_gtpro      # 只构建指定机型（tag 包含匹配）
    python3 package.py --list   # 输出 JSON: [{tag,name,model,match}...]（供 CI matrix）
环境变量:
    CB_NDK      指定编译器（如 .../ndk-aarch64 或 aarch64-linux-android34-clang）
    CB_STRICT=1 编译加 -Werror
    未指定 CB_NDK 时依次找 ANDROID_NDK_HOME / ANDROID_NDK_ROOT / ANDROID_NDK_LATEST_HOME，
    再找 PATH 中的 aarch64-linux-android*-clang / ndk-aarch64。
"""
import os, sys, glob, json, re, shutil, subprocess, zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
PLAT = os.path.join(ROOT, "platforms")
SRC = os.path.join(ROOT, "src")
DIST = os.path.join(ROOT, "dist")
BIN = "chargeboostd"
UPDATE_BASE = os.environ.get("CB_UPDATE_BASE", "https://raw.githubusercontent.com/Analytical-CN/ChargeBoost/main/update")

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


def build_one(cfile):
    tag = os.path.basename(cfile)[len("for_"):-len(".c")]
    meta = parse_platform(cfile)
    missing = [k for k in REQUIRED if not meta.get(k)]
    if missing:
        sys.exit(f"error: {os.path.basename(cfile)} 缺少元数据: {', '.join('CB_' + m for m in missing)}")
    meta.setdefault("VERSION", "v1.0")
    meta.setdefault("VERSION_CODE", "1")
    meta.setdefault("REAPPLY_NOTE", "")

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
    print(f"[build] {tag}  ({' '.join(cc)})")
    subprocess.run(cmd, check=True)

    # 2) module.prop
    with open(os.path.join(out, "module.prop"), "w", encoding="utf-8") as f:
        f.write("id=charge_boost\n")
        f.write(f"name={meta['NAME']}\n")
        f.write(f"version={meta['VERSION']}\n")
        f.write(f"versionCode={meta['VERSION_CODE']}\n")
        f.write("author=Analytical_CN\n")
        f.write(f"description={meta['DESCRIPTION']}\n")
        upd = meta.get("UPDATE_JSON") or f"{UPDATE_BASE}/{tag}.json"
        f.write(f"updateJson={upd}\n")

    # 3) 模板生成 service.sh / uninstall.sh / README.md / customize.sh
    for name, mode in (("service.sh", 0o755), ("uninstall.sh", 0o755), ("README.md", 0o644)):
        src = os.path.join(SRC, name + ".in")
        txt = render(open(src, encoding="utf-8").read(), meta)
        dst = os.path.join(out, name)
        with open(dst, "w", encoding="utf-8") as f:
            f.write(txt)
        os.chmod(dst, mode)

    # customize.sh: 安装时校验机型，装错包直接中止
    models = "|".join(x.strip() for x in meta["MATCH"].split(",") if x.strip())
    meta["MATCH"] = models
    customize = render(open(os.path.join(SRC, "customize.sh.in"), encoding="utf-8").read(), meta)
    with open(os.path.join(out, "customize.sh"), "w", encoding="utf-8") as f:
        f.write(customize)
    os.chmod(os.path.join(out, "customize.sh"), 0o755)

    # 4) 默认 config.prop（工作文件 CB_CONFIG 块，缺省给最小内容）
    cfg = meta["CONFIG"] or "# Charge Boost 配置\nENABLE=1\n"
    with open(os.path.join(out, "config.prop"), "w", encoding="utf-8") as f:
        f.write(cfg + "\n")
    os.chmod(os.path.join(out, BIN), 0o755)

    # 5) zip
    zip_path = os.path.join(DIST, f"charge_boost_for_{tag}.zip")
    files = ("module.prop", "service.sh", "uninstall.sh", "customize.sh", "config.prop", "README.md", BIN)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for fn in files:
            fp = os.path.join(out, fn)
            if os.path.exists(fp):
                z.write(fp, fn)
    print(f"[ok] {zip_path}")
    return {"tag": tag, "name": meta["NAME"], "model": meta["MODEL"], "match": meta["MATCH"]}


def main():
    files = sorted(glob.glob(os.path.join(PLAT, "for_*.c")))
    if "--list" in sys.argv:
        out = []
        for c in files:
            tag = os.path.basename(c)[len("for_"):-len(".c")]
            meta = parse_platform(c)
            out.append({"tag": tag, "name": meta.get("NAME", ""),
                        "model": meta.get("MODEL", ""), "match": meta.get("MATCH", "")})
        print(json.dumps(out, ensure_ascii=False))
        return
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args:
        files = [f for f in files if any(a in f for a in args)]
    if not files:
        sys.exit("error: platforms/for_*.c 不存在")
    os.makedirs(DIST, exist_ok=True)
    for c in files:
        build_one(c)


if __name__ == "__main__":
    main()
