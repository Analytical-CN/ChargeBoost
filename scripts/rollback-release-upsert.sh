#!/usr/bin/env bash
# @behavior: rollback-release-upsert
# @reads: remote
# @writes: remote
# @side-effect: yes
# @rollback: rollback-release-upsert
# @idempotent: yes
# 删除仍为草稿的 Release；已发布则不动（不可逆）。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need python3
exec python3 "$FRAMEWORK_PROJECT/lib/gh_release.py" rollback-upsert
