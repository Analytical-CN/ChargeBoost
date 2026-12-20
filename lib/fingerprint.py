#!/usr/bin/env python3
"""fingerprint 行为实现（规范 §8）。

指纹输入 = 源码（src + 该平台工作文件）+ 工具链（编译器路径/版本/编译参数）。
与上次缓存 .framework/fingerprint-cache.json 比对，产出每个平台是否需要重编。
无变化且二进制哈希仍匹配上次缓存时跳过。输出 dist/fingerprint.json 供 build 消费。
"""
import glob
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

PROJECT = Path(os.environ.get("FRAMEWORK_PROJECT", ".")).resolve()
DIST = PROJECT / "dist"
CACHE = PROJECT / ".framework" / "fingerprint-cache.json"
BIN = "chargeboostd"


def log(msg):
    print(msg, file=sys.stderr)


def fail(msg, code=10):
    print(msg, file=sys.stderr)
    sys.exit(code)


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        fail(f"读取 {p} 失败: {e}", 50)


def write_json_atomic(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".tmp.{os.getpid()}")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def compiler_info():
    """调用 package.py --print-compiler，保持编译器探测规则单一来源。"""
    p = subprocess.run(
        [sys.executable, str(PROJECT / "package.py"), "--print-compiler"],
        capture_output=True, text=True,
    )
    if p.returncode != 0 or not p.stdout.strip():
        lines = (p.stderr or "").strip().splitlines()
        fail("找不到 aarch64 编译器: " + (lines[-1] if lines else f"rc={p.returncode}"), 20)
    cc = p.stdout.strip().splitlines()[0]
    try:
        v = subprocess.run([cc, "--version"], capture_output=True, text=True, timeout=15)
        lines = (v.stdout or v.stderr or "").strip().splitlines()
        ver_line = lines[0] if lines else "unknown"
    except (OSError, subprocess.SubprocessError):
        ver_line = "unknown"
    return cc, ver_line


def platforms():
    p = subprocess.run(
        [sys.executable, str(PROJECT / "package.py"), "--list"],
        capture_output=True, text=True,
    )
    if p.returncode != 0:
        fail("读取平台列表失败: " + (p.stderr.strip() or f"rc={p.returncode}"), 10)
    try:
        data = json.loads(p.stdout)
    except ValueError as e:
        fail(f"平台列表 JSON 无效: {e}", 10)
    if not isinstance(data, list) or not data:
        fail("没有可用平台", 10)
    return data


def platform_fingerprint(tag, cc, ver_line, strict):
    src_files = sorted(
        glob.glob(str(PROJECT / "src" / "*.c"))
        + glob.glob(str(PROJECT / "src" / "*.h"))
        + [str(PROJECT / "platforms" / f"for_{tag}.c")]
    )
    h = hashlib.sha256()
    for f in src_files:
        rel = os.path.relpath(f, PROJECT)
        h.update(rel.encode("utf-8") + b"\0")
        with open(f, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 16), b""):
                h.update(chunk)
        h.update(b"\0")
    flags = ["-O2", "-s", "-Wall", "-Wextra"] + (["-Werror"] if strict else [])
    h.update(f"cc={cc}\nver={ver_line}\nflags={' '.join(flags)}\n".encode("utf-8"))
    return h.hexdigest()


def main():
    cc, ver_line = compiler_info()
    strict = os.environ.get("CB_STRICT") == "1"
    cache = read_json(CACHE, {})
    if not isinstance(cache, dict):
        cache = {}
    plan = {}
    need, skip = [], []
    for plat in platforms():
        tag = plat["tag"]
        fp = platform_fingerprint(tag, cc, ver_line, strict)
        binp = DIST / "bin" / tag / BIN
        prev = cache.get(tag) if isinstance(cache.get(tag), dict) else {}
        unchanged = False
        if prev.get("fingerprint") == fp and binp.is_file():
            try:
                unchanged = sha256_file(binp) == prev.get("binary_sha")
            except OSError:
                unchanged = False
        plan[tag] = {
            "fingerprint": fp,
            "compiler": cc,
            "binary": str(binp),
            "needs_build": not unchanged,
        }
        (skip if unchanged else need).append(tag)
    write_json_atomic(DIST / "fingerprint.json", {
        "compiler": cc,
        "compiler_version": ver_line,
        "strict": strict,
        "platforms": plan,
    })
    log(f"[fingerprint] build={need or '-'} skip={skip or '-'}")
    print(json.dumps({"needs_build": need, "skipped": skip}, ensure_ascii=False))


if __name__ == "__main__":
    main()
