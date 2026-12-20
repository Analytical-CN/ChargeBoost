#!/usr/bin/env bash
# @behavior: verify-authorization
# @requires: resolve-version
# @reads: none
# @writes: none
# @side-effect: no
# @idempotent: yes
# 静默校验预配置凭据具备仓库 push 权限（不询问、不输出 token）。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need python3
exec python3 "$FRAMEWORK_PROJECT/lib/gh_release.py" authorize
