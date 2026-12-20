"""Charge Boost 版本适配器（规范 §3）。

版本格式（FRAMEWORK_VERSION 不含 v 前缀，tag 由框架拼接）：
  release: <major>.<minor>.<patch>         例 1.1.0     -> tag v1.1.0
  dev:     <major>.<minor>.<patch>-dev.<seq> 例 1.1.0-dev.1 -> tag dev-v1.1.0-dev.1

游标结构（version-state/<channel>，框架持有）:
  {"baseline": "1.1.0", "dev_seq": 0, "rel_seq": 0}

规则：
- dev 每次 next 递增 dev_seq，只追加预发布标识，消耗 dev 序号、不消耗 release 号；
- release 第一次 next 返回 baseline 本身，之后 rel_seq 每加一 patch 递增 1
  （升 minor/major 时由维护者同步改两个 version-state 的 baseline 与 config 的 CB_BASELINE）；
- compare 是全序：先比基线数值，再比通道（dev < release），同通道比序号；
  因此同一基线下 1.1.0-dev.N < 1.1.0。
"""
import os
import re
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
PAT = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-dev\.(\d+))?$")


def _config_baseline() -> str:
    """新机器缺少 version-state 时的基线回落（config/chain.conf -> chain.local.conf）。"""
    val = "1.0.0"
    for name in ("chain.conf", "chain.local.conf"):
        p = PROJECT / "config" / name
        if not p.is_file():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.startswith("CB_BASELINE="):
                v = line.split("=", 1)[1].strip()
                if PAT.fullmatch(v) and "-dev." not in v:
                    val = v
    return val


def _broken(cursor: dict) -> bool:
    return not cursor or str(cursor.get("baseline", "0.0.0")) in ("", "0.0.0")


class Adapter:
    def resolve(self, v: str):
        m = PAT.fullmatch(v or "")
        if not m:
            return None
        base = f"{int(m.group(1))}.{int(m.group(2))}.{int(m.group(3))}"
        if m.group(4) is not None:
            return {"baseline": base, "channel": "dev", "seq": int(m.group(4))}
        return {"baseline": base, "channel": "release", "seq": 0}

    def validate(self, v: str) -> bool:
        return self.resolve(v) is not None

    def next(self, channel: str, cursor: dict) -> str:
        """就地推进游标并返回下一版本；沙箱检查传快照游标，不写真实状态。"""
        if _broken(cursor):
            cursor["baseline"] = _config_baseline()
            cursor["dev_seq"] = max(int(cursor.get("dev_seq", 0)), 0)
            cursor["rel_seq"] = max(int(cursor.get("rel_seq", 0)), 0)
        base = cursor["baseline"]
        if channel == "dev":
            cursor["dev_seq"] = int(cursor.get("dev_seq", 0)) + 1
            return f"{base}-dev.{cursor['dev_seq']}"
        if channel != "release":
            raise ValueError(f"未知通道: {channel}")
        rel = int(cursor.get("rel_seq", 0)) + 1
        cursor["rel_seq"] = rel
        if rel == 1:
            return base
        major, minor, patch = (int(x) for x in base.split("."))
        return f"{major}.{minor}.{patch + rel - 1}"

    def compare(self, a: str, b: str) -> int:
        ra, rb = self.resolve(a), self.resolve(b)
        if ra is None or rb is None:
            raise ValueError(f"无法比较: {a}, {b}")

        def key(r):
            base = tuple(int(x) for x in r["baseline"].split("."))
            return (base, 0 if r["channel"] == "dev" else 1, r["seq"])

        ka, kb = key(ra), key(rb)
        return (ka > kb) - (ka < kb)
