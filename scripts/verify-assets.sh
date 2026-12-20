#!/usr/bin/env bash
# @behavior: verify-assets
# @requires: assets-upload
# @reads: artifacts,remote
# @writes: artifacts
# @side-effect: no
# @idempotent: yes
# 下载远端资产逐项比对哈希；不一致失败由框架回滚（删资产与草稿）。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need python3
exec python3 "$FRAMEWORK_PROJECT/lib/gh_release.py" verify-assets
