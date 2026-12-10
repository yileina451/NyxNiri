NYXURI_ZSH_CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/zsh"

_nyxuri_heading() {
    printf '\033[1;35m  %s\033[0m\n' "$1"
}

_nyxuri_help_row() {
    printf '    %-28s -> %s\n' "$1" "$2"
}

_nyxhelp_render() {
    local section="${1:-all}"
    case "$section" in
        header)
            _nyxuri_heading "Nyxuri Dotfiles 终端与桌面速查手册"
            return
            ;;
        cli)
            _nyxuri_heading "Nyxuri CLI 与配置快照"
            _nyxuri_help_row "nyxuri" "打开控制面板主菜单"
            _nyxuri_help_row "nyxuri install config" "只部署配置，不安装全局依赖"
            _nyxuri_help_row "nyxuri update" "更新源码并选择是否同步配置"
            _nyxuri_help_row "nyxuri doctor" "检查插件状态与系统环境"
            _nyxuri_help_row "nyxuri list" "查看插件及其开关状态"
            _nyxuri_help_row "nyxuri snapshot / rollback" "创建或恢复配置快照"
            return
            ;;
        proxy)
            _nyxuri_heading "网络代理控制"
            _nyxuri_help_row "proxy_on [端口/地址]" "自动识别或手动开启代理"
            _nyxuri_help_row "proxy_off" "关闭终端与桌面会话代理"
            _nyxuri_help_row "proxy_status" "检查代理连通性与公网 IP"
            _nyxuri_help_row "ask_agy" "开启代理后运行 agy"
            return
            ;;
        pkg)
            _nyxuri_heading "包管理与清理"
            _nyxuri_help_row "up / update" "运行系统与软件包更新"
            _nyxuri_help_row "in [包名]" "安装软件包；无参数时打开模糊搜索"
            _nyxuri_help_row "se [关键字]" "搜索并交互安装软件包"
            _nyxuri_help_row "un [关键字]" "搜索并交互卸载软件包"
            _nyxuri_help_row "clean [-n]" "清理缓存与日志；-n 只预览"
            return
            ;;
        keys)
            _nyxuri_heading "Niri 桌面核心快捷键"
            _nyxuri_help_row "Mod + Return" "启动 Kitty 终端"
            _nyxuri_help_row "Mod + R / Mod + E" "启动 Launcher / 文件管理器"
            _nyxuri_help_row "Mod + Q" "关闭当前窗口"
            _nyxuri_help_row "Mod + Tab" "切换工作区概览"
            _nyxuri_help_row "Mod + W / Ctrl + W" "壁纸选择器 / 随机换壁纸"
            _nyxuri_help_row "Mod + Shift + R" "重载 Niri 配置"
            return
            ;;
        shell)
            _nyxuri_heading "终端补全与 fzf"
            _nyxuri_help_row "Tab" "采纳行内建议，或触发补全"
            _nyxuri_help_row "Ctrl + R" "用 fzf 搜索历史命令"
            _nyxuri_help_row "Ctrl + Alt + F" "用 fzf 查找文件"
            _nyxuri_help_row "Ctrl + V" "粘贴系统剪贴板"
            return
            ;;
        all|"")
            for section in cli proxy pkg keys shell; do
                _nyxhelp_render "$section"
                printf '\n'
            done
            return
            ;;
        *)
            printf '[!] 未知速查栏目：%s\n' "$section" >&2
            return 2
            ;;
    esac
}

nyxhelp() {
    local section="${1:-}" selected config_quoted preview_cmd
    local -a selected_words
    if [[ "$section" == "--section" ]]; then
        section="${2:-all}"
    fi
    if [[ -n "$section" ]]; then
        _nyxhelp_render "$section"
        return
    fi
    if [[ ! -o interactive ]] || (( ! $+commands[fzf] )); then
        _nyxhelp_render all
        return
    fi

    printf -v config_quoted '%q' "$NYXURI_ZSH_CONFIG_DIR/config.zsh"
    preview_cmd="zsh -fc 'source ${config_quoted}; _nyxhelp_render {2}'"
    selected=$(printf '%s\n' \
        '1. cli    Nyxuri CLI & 配置快照' \
        '2. proxy  网络代理控制 (Proxy)' \
        '3. pkg    包管理与缓存清理' \
        '4. keys   Niri 桌面核心快捷键' \
        '5. shell  终端补全与 fzf 导航' \
        '6. all    显示全量手册' |
        fzf --prompt='nyxhelp > ' \
            --header='[↑/↓] 移动 | [Enter] 查看 | [Esc] 退出' \
            --preview-window='right:65%:wrap' --preview "$preview_cmd") || return 0
    selected_words=(${=selected})
    _nyxhelp_render "${selected_words[2]}"
}

_proxy_sync_desktop() {
    (( $+commands[dbus-update-activation-environment] )) || return 127
    dbus-update-activation-environment --systemd "$@"
}

proxy_on() {
    local http_proxy_url="" socks_proxy_url="" address="" detected entry kind url

    if (( $# > 1 )); then
        printf '[!] 用法：proxy_on [端口/地址]\n' >&2
        return 2
    elif (( $# == 1 )); then
        address="$1"
        if [[ "$address" == <-> ]]; then
            address="127.0.0.1:$address"
        fi
        if [[ -z "$address" ]]; then
            printf '[!] 代理地址不能为空\n' >&2
            return 2
        fi
        case "$address" in
            http://*|https://*)
                http_proxy_url="$address"
                socks_proxy_url="$address"
                ;;
            socks5://*|socks5h://*)
                http_proxy_url="$address"
                socks_proxy_url="$address"
                ;;
            *)
                http_proxy_url="http://$address"
                socks_proxy_url="socks5h://$address"
                ;;
        esac
    else
        if [[ ! -r "$NYXURI_ZSH_CONFIG_DIR/proxy-discover.py" ]]; then
            printf '[!] 代理探测工具不存在；请重新部署 Zsh 配置\n' >&2
            return 1
        fi
        detected=$(python3 "$NYXURI_ZSH_CONFIG_DIR/proxy-discover.py") || {
            printf '[!] 无法自动发现本机代理；先启动代理客户端，或运行 proxy_on <端口/地址>\n' >&2
            return 1
        }
        while IFS='=' read -r kind url; do
            case "$kind" in
                http) http_proxy_url="$url" ;;
                socks) socks_proxy_url="$url" ;;
            esac
        done <<< "$detected"
        if [[ -z "$http_proxy_url" ]]; then
            http_proxy_url="$socks_proxy_url"
        elif [[ -z "$socks_proxy_url" ]]; then
            socks_proxy_url="$http_proxy_url"
        fi
        if [[ -z "$http_proxy_url" ]]; then
            printf '[!] 没有检测到可用的本机代理\n' >&2
            return 1
        fi
    fi

    export http_proxy="$http_proxy_url" https_proxy="$http_proxy_url" all_proxy="$socks_proxy_url"
    export HTTP_PROXY="$http_proxy_url" HTTPS_PROXY="$http_proxy_url" ALL_PROXY="$socks_proxy_url"

    if _proxy_sync_desktop \
        "http_proxy=$http_proxy_url" "https_proxy=$http_proxy_url" "all_proxy=$socks_proxy_url" \
        "HTTP_PROXY=$http_proxy_url" "HTTPS_PROXY=$http_proxy_url" "ALL_PROXY=$socks_proxy_url"; then
        printf '[+] 终端与 D-Bus/systemd 启动程序的代理已开启 (HTTP: %s, SOCKS: %s)\n' \
            "$http_proxy_url" "$socks_proxy_url"
    else
        printf '[!] 终端代理已开启，但桌面会话环境同步失败\n' >&2
        return 1
    fi
}

proxy_off() {
    unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY
    if _proxy_sync_desktop \
        http_proxy= https_proxy= all_proxy= HTTP_PROXY= HTTPS_PROXY= ALL_PROXY=; then
        printf '[-] 终端与 D-Bus/systemd 启动程序的代理已关闭\n'
    else
        printf '[!] 终端代理已关闭，但桌面会话环境同步失败\n' >&2
        return 1
    fi
}

proxy_status() {
    local var start end code
    printf '%s\n' '--- 代理环境变量 (Proxy Env) ---'
    for var in http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY; do
        if (( ${+parameters[$var]} )); then
            printf '%s: %s\n' "$var" "${(P)var}"
        else
            printf '%s: [未设置]\n' "$var"
        fi
    done

    if (( ! $+commands[curl] )); then
        printf '[!] 缺少 curl，无法测试代理连通性\n' >&2
        return 1
    fi
    printf '\n%s\n' '--- 连通性测试 (Connectivity) ---'
    for var in https://www.google.com https://github.com; do
        start=$(date +%s%3N)
        code=$(curl -I -s --connect-timeout 3 --max-time 3 -o /dev/null -w '%{http_code}' "$var" 2>/dev/null)
        end=$(date +%s%3N)
        if [[ "$code" == 200 || "$code" == 301 || "$code" == 302 ]]; then
            printf '%s：成功 (HTTP %s, %s ms)\n' "$var" "$code" "$(( end - start ))"
        else
            printf '%s：失败\n' "$var"
        fi
    done

    printf '\n%s\n' '--- IP 地理位置 (IP Location) ---'
    curl -s --connect-timeout 3 --max-time 3 https://cip.cc 2>/dev/null | head -n 3
}

ask_agy() {
    proxy_on || return
    agy "$@"
}

up() {
    nyxuri pkg upgrade "$@"
}

function in {
    if (( $# == 0 )); then
        se
    else
        nyxuri pkg install "$@"
    fi
}

se() {
    local query="${(j: :)@}" selected entry name
    local -a packages
    if (( ! $+commands[fzf] )); then
        nyxuri pkg search "$query"
        return $?
    fi

    selected=$(nyxuri pkg search "$query" |
        fzf --multi --disabled --prompt='search > ' \
            --header='aur <kw> → AUR | pac <kw> → 仓库 | [Tab] 多选' \
            --query="$query" \
            --bind 'change:reload(nyxuri pkg search {q})' \
            --preview 'nyxuri pkg info {2}' --preview-window 'right:60%:wrap') || return 0

    while IFS= read -r entry; do
        [[ -n "$entry" ]] || continue
        name="${entry#*] }"
        if [[ "$entry" == '[AUR]'* ]]; then
            packages+=("aur/$name")
        else
            packages+=("repo/$name")
        fi
    done <<< "$selected"
    (( ${#packages} )) && in "${packages[@]}"
}

un() {
    local query="${(j: :)@}" selected
    if (( ! $+commands[fzf] )); then
        printf '[!] 未找到 fzf，显示已安装软件包列表\n' >&2
        nyxuri pkg installed "$@"
        return
    fi
    selected=$(nyxuri pkg installed |
        fzf --multi --prompt='remove > ' \
            --header='[Tab] 多选 | [Enter] 卸载 | [Esc] 取消' \
            --query="$query" \
            --preview 'nyxuri pkg info {1}' --preview-window 'right:60%:wrap') || return 0
    [[ -n "$selected" ]] && nyxuri pkg remove "${(@f)selected}"
}

if [[ -o interactive ]]; then
    setopt AUTO_CD HIST_IGNORE_ALL_DUPS HIST_SAVE_NO_DUPS SHARE_HISTORY
    HISTSIZE=10000
    SAVEHIST=10000
    HISTFILE="${XDG_STATE_HOME:-$HOME/.local/state}/zsh/history"
    if ! mkdir -p -- "${HISTFILE:h}"; then
        printf '[!] 无法创建 Zsh 历史记录目录：%s\n' "${HISTFILE:h}" >&2
    fi

    fpath=("$NYXURI_ZSH_CONFIG_DIR/functions" /usr/share/zsh/site-functions $fpath)
    autoload -Uz compinit
    compinit

    _nyxuri_load_plugin() {
        local name="$1" path="$2"
        if [[ -r "$path" ]]; then
            source "$path" || {
                printf '[!] Zsh 插件加载失败：%s\n' "$name" >&2
                return 1
            }
        else
            printf '[!] 缺少 Zsh 插件：%s；可运行 nyxuri on zsh 补齐\n' "$name" >&2
            return 1
        fi
    }

    _nyxuri_load_plugin "fzf-tab" \
        /usr/share/zsh/plugins/fzf-tab-git/fzf-tab.plugin.zsh || true
    if (( $+commands[fzf] )); then
        source <(fzf --zsh) || printf '[!] fzf Zsh 集成加载失败\n' >&2
    else
        printf '[!] 缺少 fzf；模糊搜索功能不可用\n' >&2
    fi
    _nyxuri_load_plugin "zsh-autopair" \
        /usr/share/zsh/plugins/zsh-autopair/autopair.plugin.zsh || true
    _nyxuri_load_plugin "zsh-autosuggestions" \
        /usr/share/zsh/plugins/zsh-autosuggestions/zsh-autosuggestions.zsh || true
    _nyxuri_load_plugin "fast-syntax-highlighting" \
        /usr/share/zsh/plugins/fast-syntax-highlighting/fast-syntax-highlighting.plugin.zsh || true

    _nyxuri_smart_tab() {
        if [[ -n "$POSTDISPLAY" ]] && (( $+widgets[autosuggest-accept] )); then
            zle autosuggest-accept
        else
            zle expand-or-complete
        fi
    }
    zle -N _nyxuri_smart_tab
    bindkey '^I' _nyxuri_smart_tab

    _nyxuri_paste_clipboard() {
        local clipboard
        if (( $+commands[wl-paste] )); then
            clipboard=$(wl-paste --no-newline) || {
                printf '[!] 无法读取系统剪贴板\n' >&2
                return 1
            }
        else
            printf '[!] 缺少 wl-paste，无法粘贴系统剪贴板\n' >&2
            return 1
        fi
        zle -U "$clipboard"
    }
    zle -N _nyxuri_paste_clipboard
    bindkey '^V' _nyxuri_paste_clipboard

    if [[ "$TERM" != "linux" ]] && (( $+commands[starship] )); then
        eval "$(starship init zsh)"
    fi
    if (( $+commands[fastfetch] )); then
        if [[ "$TERM" == "xterm-kitty" || -n "${KITTY_WINDOW_ID:-}" ]]; then
            fastfetch
        else
            fastfetch --logo none
        fi
    fi

    alias clear='printf "\033[2J\033[3J\033[1;1H"'
    alias celar='printf "\033[2J\033[3J\033[1;1H"'
    alias claer='printf "\033[2J\033[3J\033[1;1H"'
    alias update='up'
    alias clean='nyxuri clean'
    if (( $+commands[eza] )); then
        if [[ "$TERM" != "linux" ]]; then
            alias ls='eza --icons=auto'
        else
            alias ls='eza'
        fi
    fi
fi
