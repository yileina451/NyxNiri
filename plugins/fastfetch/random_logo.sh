#!/bin/bash

CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/fastfetch"
LOGO_DIR="$CONFIG_DIR/logos"
STATE_FILE="$CONFIG_DIR/.logo_sequence"
FIRST_FILE="$CONFIG_DIR/.logo_first"

# 获取所有图片（按文件名排序，保证一致性）
all_pics=()
while IFS= read -r -d '' file; do
    all_pics+=("${file##*/}")
done < <(find "$LOGO_DIR" -maxdepth 1 -type f \( -iname "*.png" -o -iname "*.jpg" -o -iname "*.jpeg" -o -iname "*.gif" -o -iname "*.webp" \) -print0 2>/dev/null | sort -z)

if [ ${#all_pics[@]} -eq 0 ]; then
    exit 1   # 无图片，fastfetch 使用默认
fi

# 读取剩余列表
remaining_pics=()
if [ -f "$STATE_FILE" ] && [ -s "$STATE_FILE" ]; then
    mapfile -t stored_pics < "$STATE_FILE"
    for stored in "${stored_pics[@]}"; do
        name="${stored##*/}"
        for pic in "${all_pics[@]}"; do
            if [ "$pic" = "$name" ]; then
                remaining_pics+=("$name")
                break
            fi
        done
    done
fi

# 如果剩余列表为空（首次运行或轮完一轮），重新打乱并检查首图重复
new_cycle=0
if [ ${#remaining_pics[@]} -eq 0 ]; then
    first=""
    if [ -f "$FIRST_FILE" ]; then
        read -r first < "$FIRST_FILE"
        first="${first##*/}"
    fi

    shuffle() {
        if command -v shuf &>/dev/null; then
            shuf -e "$@"
        else
            sort -R <<< "$(printf '%s\n' "$@")"
        fi
    }

    mapfile -t candidate < <(shuffle "${all_pics[@]}")
    if [ ${#candidate[@]} -eq 0 ]; then
        candidate=("${all_pics[@]}")
    fi
    if [ -n "$first" ] && [ ${#candidate[@]} -gt 1 ] && [ "${candidate[0]}" = "$first" ]; then
        temp="${candidate[0]}"
        candidate[0]="${candidate[1]}"
        candidate[1]="$temp"
    fi
    remaining_pics=("${candidate[@]}")
    new_cycle=1
fi

selected="${remaining_pics[0]}"
new_remaining=("${remaining_pics[@]:1}")

if [ ${#new_remaining[@]} -eq 0 ]; then
    > "$STATE_FILE"
else
    printf "%s\n" "${new_remaining[@]}" > "$STATE_FILE"
fi

if [ "$new_cycle" -eq 1 ]; then
    printf "%s\n" "$selected" > "$FIRST_FILE"
fi

printf "%s/%s\n" "$LOGO_DIR" "$selected"
