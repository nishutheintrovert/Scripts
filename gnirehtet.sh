#!/usr/bin/env bash
set -euo pipefail

gnirehtet_exe=$(command -v gnirehtet.exe)
gnirehtet_dir="$(cygpath -m "$(dirname "$gnirehtet_exe")")"

GNIREHTET_APK="$(cygpath -wa "$gnirehtet_dir/gnirehtet.apk")"
export GNIREHTET_APK

exec "$gnirehtet_dir/gnirehtet.exe" run -d 1.1.1.1,8.8.8.8
