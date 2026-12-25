#!/bin/bash
# 用法：run_tests.sh <副本> <清单> <份号> <总份数> <日志>
cd "$1" || exit 9
files=$(awk -v n="$4" -v k="$3" 'NR%n==k' "$2")
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$1/src" TMPDIR="$6"
mkdir -p "$TMPDIR"
timeout 1700 "$7" -m pytest -q --maxfail=200 -p no:cacheprovider --basetemp="$6/pt" $files < /dev/null > "$5" 2>&1
echo "exit $?" >> "$5"
rm -rf "$6/pt"
