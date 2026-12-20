#!/usr/bin/env bash
# @behavior: deploy
# @requires: commit
# @reads: artifacts
# @writes: device
# @side-effect: yes
# @rollback: rollback-deploy
# @idempotent: no
# 把 dev 产物部署到 CB_DEPLOY_TARGETS 配置的测试设备（备份原模块，失败可还原）。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need python3
exec python3 "$FRAMEWORK_PROJECT/lib/deploy.py" deploy
