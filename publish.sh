#!/usr/bin/env bash
# Charge Boost 上传链入口（release 通道，规范 §0）。stdout 仅一行 JSON；日志走 stderr。
# 用法: ./publish.sh [--verbose]（--verbose 仅供人调试）
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FW="${CB_FRAMEWORK:-$HOME/Data/FrameWork/发版链规范及其框架runner}"
entry_fail() {
    printf '{"ok":false,"code":%s,"behavior":"entry","rollback":"none","hint":"%s"}\n' "$1" "$2"
    exit 1
}
[ -f "$FW/runner.py" ] || entry_fail 20 "framework runner not found: $FW (set CB_FRAMEWORK)"
command -v python3 >/dev/null 2>&1 || entry_fail 20 "python3 not found"
cd "$ROOT"
args=(run release --project "$ROOT")
case "${1:-}" in
    "") ;;
    --verbose) args+=(--verbose) ;;
    *) entry_fail 10 "unknown option; usage: publish.sh [--verbose]" ;;
esac
exec python3 "$FW/runner.py" "${args[@]}"
