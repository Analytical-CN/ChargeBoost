#!/usr/bin/env bash
# @behavior: release-upsert
# @requires: git-sync
# @reads: artifacts
# @writes: remote
# @side-effect: yes
# @rollback: rollback-release-upsert
# @idempotent: yes
# 创建或更新本版草稿 Release（draft=true）；不发布。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need python3
exec python3 "$FRAMEWORK_PROJECT/lib/gh_release.py" upsert
