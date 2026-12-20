#!/usr/bin/env bash
# @behavior: assets-upload
# @requires: release-upsert
# @reads: artifacts
# @writes: remote
# @side-effect: yes
# @rollback: rollback-assets-upload
# @idempotent: yes
# 上传 manifest.assets 全部资产到草稿 Release（同名先删后传）。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need python3
exec python3 "$FRAMEWORK_PROJECT/lib/gh_release.py" upload
