#!/usr/bin/env bash
# @behavior: rollback-deploy
# @reads: device
# @writes: device
# @side-effect: yes
# @rollback: rollback-deploy
# @idempotent: yes
# 逆序还原所有已登记部署目标；幂等，失败停止并标 partial。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need python3
exec python3 "$FRAMEWORK_PROJECT/lib/deploy.py" rollback
