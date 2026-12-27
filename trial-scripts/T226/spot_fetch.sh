#!/bin/bash
# 抽查：把帮手给的网址原样取回来（只读公开网页，不带任何项目或个人信息）。
SP=$1
while IFS=$'\t' read -r key url; do
  code=$(curl -sS -L --max-time 15 -A "Mozilla/5.0 (X11; Linux x86_64) spot-check" -o "$SP/t275/spot_dl/$key.html" -w '%{http_code}' "$url" 2>/dev/null)
  echo "$key $code $(stat -c %s "$SP/t275/spot_dl/$key.html" 2>/dev/null)"
done < "$SP/t275/spot_urls.tsv"
echo done
