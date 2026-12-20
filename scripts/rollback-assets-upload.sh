#!/usr/bin/env bash
# @behavior: rollback-assets-upload
# @reads: remote
# @writes: remote
# @side-effect: yes
# @rollback: rollback-assets-upload
# @idempotent: yes
# 删除已上传资产（按状态记录）；404 视为成功。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need python3
exec python3 "$FRAMEWORK_PROJECT/lib/gh_release.py" rollback-assets
