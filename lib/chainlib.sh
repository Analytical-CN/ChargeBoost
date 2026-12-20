# Charge Boost 工程公共库（规范 §4：工程内公共库；框架库由框架提供，不复制）
# 由行为脚本在 source "${FRAMEWORK_BOOTSTRAP}" 之后 source。
# 只做路径/配置/JSON 小工具与原子写；业务规则留在各行为或 lib/*.py。

cb_root() {
    printf '%s\n' "${FRAMEWORK_PROJECT:?runner 未注入 FRAMEWORK_PROJECT}"
}

# 原子写文件：cb_atomic_write <path> <content-from-stdin>
cb_atomic_write() {
    local path=$1 tmp
    mkdir -p "$(dirname "$path")" || return 1
    tmp=$(mktemp "${path}.tmp.XXXXXX") || return 1
    if ! cat >"$tmp"; then rm -f "$tmp"; return 1; fi
    if ! mv -f "$tmp" "$path"; then rm -f "$tmp"; return 1; fi
}

# 读取 config/chain.conf + config/chain.local.conf；环境变量优先（调用方临时覆盖）。
# 后加载的文件覆盖先加载的（local 覆盖公共默认），但环境预先导出的 CB_* 最高优先。
# 仅接受 CB_ 开头的大写键，值按原样导出（不做 eval）。
cb_load_config() {
    local root=$1 file line key val k
    local -a preset=()
    local -A vals=()
    while IFS= read -r k; do
        case "$k" in CB_*) preset+=("$k") ;; esac
    done < <(compgen -e)
    for file in "$root/config/chain.conf" "$root/config/chain.local.conf"; do
        [ -f "$file" ] || continue
        while IFS= read -r line || [ -n "$line" ]; do
            line=${line%$'\r'}
            case "$line" in ''|'#'*) continue ;; esac
            case "$line" in
                *=*) key=${line%%=*}; val=${line#*=} ;;
                *) die "配置格式错误（$file）: $line" 50 ;;
            esac
            if [[ ! "$key" =~ ^CB_[A-Z0-9_]+$ ]]; then
                die "配置键非法（$file）: $key（仅允许 CB_ 大写键）" 50
            fi
            vals["$key"]=$val
        done <"$file"
    done
    for key in "${!vals[@]}"; do
        local is_env=0
        for k in "${preset[@]}"; do
            [ "$k" = "$key" ] && { is_env=1; break; }
        done
        [ "$is_env" = 1 ] || export "$key=${vals[$key]}"
    done
}

# 依赖检查；缺失按环境错误 20 退出
cb_need() {
    local cmd
    for cmd in "$@"; do
        command -v "$cmd" >/dev/null 2>&1 || die "缺少命令: $cmd" 20
    done
}
