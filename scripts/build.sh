#!/usr/bin/env bash
# @behavior: build
# @requires: fingerprint
# @reads: artifacts
# @writes: artifacts
# @side-effect: no
# @idempotent: yes
# 只编译 fingerprint 判定需重编的平台；二进制落 dist/bin/<tag>/。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need python3
exec python3 "$FRAMEWORK_PROJECT/lib/build.py"
