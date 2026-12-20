#!/usr/bin/env bash
# @behavior: verify
# @requires: deploy
# @reads: artifacts,device
# @writes: artifacts
# @side-effect: no
# @idempotent: yes
# 独立验证行为：校验产物完整性/设备部署并写 dist/dev-verified.json。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need python3
exec python3 "$FRAMEWORK_PROJECT/lib/artifacts.py" verify
