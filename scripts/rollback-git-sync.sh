#!/usr/bin/env bash
# @behavior: rollback-git-sync
# @reads: remote
# @writes: none
# @side-effect: no
# @idempotent: yes
# 源码提交推送到远端不可安全撤回（可能已有他人基于其提交），保留为幂等无害残留。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
log "已推送的源码提交保留（不强制回退远端分支）"
emit '{"kept":true}'
