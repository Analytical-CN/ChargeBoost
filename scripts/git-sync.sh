#!/usr/bin/env bash
# @behavior: git-sync
# @requires: verify-provenance
# @reads: git
# @writes: remote
# @side-effect: yes
# @rollback: rollback-git-sync
# @idempotent: yes
# 只同步源码分支到远端（不推 tag）；要求工作区干净且当前分支 == CB_BRANCH。
source "${FRAMEWORK_BOOTSTRAP:?runner 未注入}"
. "$FRAMEWORK_PROJECT/lib/chainlib.sh"
cb_load_config "$FRAMEWORK_PROJECT"
cb_need git python3
cd "$FRAMEWORK_PROJECT"
branch="${CB_BRANCH:-main}"
cur=$(git symbolic-ref --quiet --short HEAD || true)
[ "$cur" = "$branch" ] || die "当前分支 '$cur' != CB_BRANCH '$branch'，拒绝同步" 10
[ -z "$(git status --porcelain)" ] || die "工作区有未提交改动，拒绝同步" 10
token=$(python3 "$FRAMEWORK_PROJECT/lib/gh_release.py" token) || exit $?
askpass="$FRAMEWORK_PROJECT/.framework/.askpass.sh"
mkdir -p "$FRAMEWORK_PROJECT/.framework"
umask 077
cat > "$askpass" <<'ASK'
#!/bin/sh
case "$1" in
  Username*) printf '%s\n' "x-access-token" ;;
  Password*) printf '%s\n' "$CB_PUSH_TOKEN" ;;
esac
ASK
chmod 700 "$askpass"
trap 'rm -f "$askpass"' EXIT
url="https://github.com/${CB_REPO}.git"
if ! CB_PUSH_TOKEN="$token" GIT_ASKPASS="$askpass" GIT_TERMINAL_PROMPT=0 \
     git push "$url" "HEAD:refs/heads/$branch" >&2; then
    die "git push 到 $url 失败" 30
fi
commit=$(git rev-parse HEAD)
log "已同步 $branch @ ${commit:0:12}"
emit "{\"synced\":true,\"branch\":\"$branch\",\"commit\":\"$commit\"}"
