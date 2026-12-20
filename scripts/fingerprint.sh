#!/usr/bin/env bash
# @behavior: fingerprint
# @requires: resolve-version
# @reads: none
# @writes: artifacts
# @side-effect: no
# @idempotent: yes
# 指纹 = 源码字节 + 工具链版本；输出 dist/fingerprint.json 供 build 消费。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need python3
exec python3 "$FRAMEWORK_PROJECT/lib/fingerprint.py"
