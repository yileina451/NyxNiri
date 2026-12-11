#!/usr/bin/env bash

LOGO_DIR="$HOME/.config/fastfetch/logos"
STATE_FILE="$HOME/.config/fastfetch/.logo_sequence"
FIRST_FILE="$HOME/.config/fastfetch/.logo_first"

all_pics=()
while IFS= read -r -d '' file; do
    all_pics+=("$file")
done < <(find "$LOGO_DIR" -maxdepth 1 -type f \( -iname "*.png" -o -iname "*.jpg" -o -iname "*.jpeg" -o -iname "*.gif" -o -iname "*.webp" \) -print0 2>/dev/null | sort -z)

if [ ${#all_pics[@]} -eq 0 ]; then
    exit 1
fi

remaining_pics=()
if [ -f "$STATE_FILE" ] && [ -s "$STATE_FILE" ]; then
    mapfile -t remaining_pics < "$STATE_FILE"
fi

if [ ${#remaining_pics[@]} -eq 0 ]; then
    first=""
    if [ -f "$FIRST_FILE" ]; then
        read -r first < "$FIRST_FILE"
    fi

    shuffle() {
        if command -v shuf &>/dev/null; then
            shuf -e "$@"
        else
            sort -R <<< "$(printf '%s\n' "$@")"
        fi
    }

    attempts=0
    max_attempts=5
    while true; do
        mapfile -t candidate < <(shuffle "${all_pics[@]}")
        if [ ${#candidate[@]} -eq 0 ]; then
            candidate=("${all_pics[@]}")
        fi
        if [ -n "$first" ] && [ "${candidate[0]}" = "$first" ]; then
            if [ ${#candidate[@]} -gt 1 ]; then
                temp="${candidate[0]}"
                candidate[0]="${candidate[1]}"
                candidate[1]="$temp"
                if [ "${candidate[0]}" = "$first" ] && [ ${#candidate[@]} -gt 2 ]; then
                    temp="${candidate[0]}"
                    candidate[0]="${candidate[2]}"
                    candidate[2]="$temp"
                fi
            fi
            if [ "${candidate[0]}" = "$first" ] && [ ${#candidate[@]} -eq 1 ]; then
                :
            else
                break
            fi
        else
            break
        fi
        attempts=$((attempts + 1))
        if [ $attempts -ge $max_attempts ]; then
            break
        fi
    done
    remaining_pics=("${candidate[@]}")
    printf '%s\n' "${remaining_pics[0]}" > "$FIRST_FILE"
fi

selected="${remaining_pics[0]}"
new_remaining=("${remaining_pics[@]:1}")

if [ ${#new_remaining[@]} -eq 0 ]; then
    > "$STATE_FILE"
else
    printf "%s\n" "${new_remaining[@]}" > "$STATE_FILE"
fi

echo "$selected"
