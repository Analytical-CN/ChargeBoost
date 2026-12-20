#!/usr/bin/env bash
# @behavior: rollback-commit
# @reads: git
# @writes: git
# @side-effect: yes
# @rollback: rollback-commit
# @idempotent: yes
# 回滚到提交前 HEAD（--mixed，保留工作区改动）；幂等，无记录即成功。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
state="$FRAMEWORK_PROJECT/.framework/commit-state.json"
[ -f "$state" ] || { emit '{"rolled_back":false}'; exit 0; }
before=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["before"])' "$state") || die "commit-state 损坏" 50
after=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["after"])' "$state") || die "commit-state 损坏" 50
cur=$(git -C "$FRAMEWORK_PROJECT" rev-parse HEAD)
if [ "$cur" = "$after" ]; then
    git -C "$FRAMEWORK_PROJECT" reset --mixed "$before" >&2
    log "已回滚本地提交 $after -> $before"
else
    log "HEAD 已不是记录提交（$cur），跳过 reset"
fi
rm -f "$state"
emit '{"rolled_back":true}'
