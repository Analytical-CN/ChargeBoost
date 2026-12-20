#!/usr/bin/env bash
# @behavior: resolve-version
# @reads: none
# @writes: none
# @side-effect: no
# @idempotent: yes
# 版本由 runner/版本适配器计算并注入，本行为只确认并输出结果数据。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
[ -n "${FRAMEWORK_VERSION:-}" ] || die "FRAMEWORK_VERSION 为空" 10
emit "{\"version\":\"$FRAMEWORK_VERSION\",\"channel\":\"$FRAMEWORK_CHANNEL\"}"
