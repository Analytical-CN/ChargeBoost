#!/usr/bin/env bash
# @behavior: verify-provenance
# @requires: verify-authorization
# @reads: artifacts
# @writes: none
# @side-effect: no
# @idempotent: yes
# 发布前校验：产物哈希 == dev 验证记录，且 HEAD == dev 验证提交；无记录拒绝。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need python3
exec python3 "$FRAMEWORK_PROJECT/lib/artifacts.py" provenance
