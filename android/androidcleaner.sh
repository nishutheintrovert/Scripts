#!/usr/bin/env sh

#	Author	: Nishikant Kanunje
#	Date	: 30/11/2026
#	Purpose	: Deletes target junk directories, empty files, and directories containing nothing other than .nomedia.

# CD into storage (exit immediately if storage path is inaccessible)
cd /storage/emulated/0 || exit 1

# Delete target junk directories and prune them from further traversal
find . \( -ipath "./Android/data" -o -ipath "./Android/obb" -o -ipath "./.trash-storage" \) -prune -o \
    -type d \( -name '.thumbnails' -o -name 'debug_log' -o -name '.temp' -o -name '.tubemate' \) -prune -print -exec rm -rf {} +

# Delete 0-byte files except .nomedia
find . \( -ipath "./Android/data" -o -ipath "./Android/obb" -o -ipath "./.trash-storage" \) -prune -o \
    -type f -empty ! -name '.nomedia' -print -exec rm -f {} +

# Bottom-up removal of empty or .nomedia-only directories
find . \( -ipath "./Android/data" -o -ipath "./Android/obb" -o -ipath "./.trash-storage" \) -prune -o \
    -type d ! -name '.' -print0 | LC_ALL=C sort -rz | xargs -0 sh -c '
    for dir in "$@"; do
        other=$(find "$dir" -mindepth 1 -maxdepth 1 \( ! -name ".nomedia" -o -type d \)) || continue
        if [ -z "$other" ]; then
            rm -f "$dir/.nomedia"
            if rmdir "$dir"; then
                printf "%s\n" "$dir"
            fi
        fi
    done
' _
