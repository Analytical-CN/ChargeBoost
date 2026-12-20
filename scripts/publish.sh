#!/usr/bin/env bash
# @behavior: publish
# @requires: verify-assets
# @reads: artifacts,remote
# @writes: remote
# @side-effect: yes
# @rollback: rollback-release-upsert
# @idempotent: yes
# 取消草稿发布（不可逆；成功即链条成功）。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need python3
exec python3 "$FRAMEWORK_PROJECT/lib/gh_release.py" publish
