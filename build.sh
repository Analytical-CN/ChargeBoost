#!/bin/sh
# 构建 platforms/for_*.c 对应的全部机型包 -> dist/charge_boost_for_<tag>.zip
# 用法: ./build.sh [机型tag...]   环境变量: CB_NDK=编译器  CB_STRICT=1 加 -Werror
set -e
cd "$(dirname "$0")"
if [ -z "$CB_NDK" ]; then
    if [ -x "$HOME/Data/devkit/bin/ndk-aarch64" ]; then
        CB_NDK="$HOME/Data/devkit/bin/ndk-aarch64"
    fi
    [ -n "$CB_NDK" ] && export CB_NDK
fi
exec python3 package.py "$@"
