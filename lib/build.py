#!/usr/bin/env python3
"""build 行为实现（规范 §8）：消费 fingerprint 清单，只编译需重编的平台。"""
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


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        fail(f"读取 {path} 失败: {e}", 50)


def save_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def main():
    plan = load_json(DIST / "fingerprint.json", None)
    if not isinstance(plan, dict) or not isinstance(plan.get("platforms"), dict):
        fail("缺少 dist/fingerprint.json，先运行 fingerprint 行为", 10)
    cache = load_json(CACHE, {})
    if not isinstance(cache, dict):
        cache = {}
    built, skipped = [], []
    for tag, info in plan["platforms"].items():
        if not info.get("needs_build"):
            skipped.append(tag)
            log(f"[build] skip {tag} (fingerprint unchanged)")
            continue
        p = subprocess.run(
            [sys.executable, str(PROJECT / "package.py"), "--compile", tag],
            capture_output=True, text=True,
        )
        if p.stderr:
            sys.stderr.write(p.stderr)
        if p.returncode != 0:
            # package.py: 20=缺编译器（环境），10=编译失败（校验）
            fail(f"[build] {tag} 编译失败 rc={p.returncode}", 20 if p.returncode == 20 else 10)
        binp = DIST / "bin" / tag / BIN
        if not binp.is_file():
            fail(f"[build] {tag} 编译后未产出 {binp}", 50)
        cache[tag] = {
            "fingerprint": info["fingerprint"],
            "binary_sha": sha256_file(binp),
        }
        save_json(CACHE, cache)
        built.append(tag)
    print(json.dumps({"built": built, "skipped": skipped}, ensure_ascii=False))


if __name__ == "__main__":
    main()
