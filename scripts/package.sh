#!/usr/bin/env bash
# @behavior: package
# @requires: build
# @reads: artifacts
# @writes: artifacts
# @side-effect: no
# @idempotent: yes
# 组装模块目录/zip/update json/manifest/release-notes（写 dist）。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need python3
python3 "$FRAMEWORK_PROJECT/package.py" --assemble \
    --version "$FRAMEWORK_VERSION" --channel "$FRAMEWORK_CHANNEL"
emit "{\"assembled\":true,\"version\":\"$FRAMEWORK_VERSION\"}"
