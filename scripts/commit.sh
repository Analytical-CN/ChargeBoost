#!/usr/bin/env bash
# @behavior: commit
# @requires: package
# @reads: git
# @writes: git
# @side-effect: yes
# @rollback: rollback-commit
# @idempotent: yes
# 仅本地提交（不推远端）；记录提交前后 HEAD 供失败回滚。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need git
cd "$FRAMEWORK_PROJECT"
git rev-parse --is-inside-work-tree >/dev/null 2>&1 || die "不是 git 仓库" 10
state="$FRAMEWORK_PROJECT/.framework/commit-state.json"
if [ -z "$(git status --porcelain)" ]; then
    rm -f "$state"
    log "无源码改动，跳过提交"
    emit '{"committed":false}'
    exit 0
fi
git config user.email >/dev/null 2>&1 || die "未配置 git user.email，无法提交" 10
before=$(git rev-parse HEAD)
git add -A
if git diff --cached --quiet; then
    rm -f "$state"
    log "无可暂存改动，跳过提交"
    emit '{"committed":false}'
    exit 0
fi
git commit -q -m "chore(release): dev v$FRAMEWORK_VERSION" >&2
after=$(git rev-parse HEAD)
mkdir -p "$FRAMEWORK_PROJECT/.framework"
printf '{"before":"%s","after":"%s","version":"%s"}\n' "$before" "$after" "$FRAMEWORK_VERSION" > "$state"
log "本地提交 $before -> $after"
emit "{\"committed\":true,\"commit\":\"$after\"}"
