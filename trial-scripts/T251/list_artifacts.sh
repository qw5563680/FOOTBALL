#!/bin/bash
# 只读：把 Actions 附件整份列一遍，存编号、名字、建的时间、到期时间；第一行写 GitHub 报的总数
out="$1"; : > "$out"; p=1
while :; do
  gh api "repos/qw5563680/FOOTBALL/actions/artifacts?per_page=100&page=$p" --jq '"T\t\(.total_count)", (.artifacts[] | "A\t\(.id)\t\(.name)\t\(.created_at)\t\(.expires_at)\t\(.expired)")' > "$out.page" || exit 1
  cat "$out.page" >> "$out"; n=$(grep -c '^A' "$out.page"); [ "$n" -lt 100 ] && break; p=$((p+1))
done
rm -f "$out.page"
