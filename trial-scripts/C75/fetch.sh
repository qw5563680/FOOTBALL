#!/bin/bash
# 把清单 C75 那 10 场的出处网页原样取回来（只读公开网页，不带任何项目或个人信息）。用法：fetch.sh <urls.tsv> <下载目录>
while IFS=$'\t' read -r key url; do
  mkdir -p "$2/$key"
  code=$(curl -sS -L --max-time 25 -A "Mozilla/5.0 (X11; Linux x86_64) evidence-check" -o "$2/$key/page.html" -w '%{http_code} %{url_effective}' "$url" 2>/dev/null)
  echo "$key $code $(stat -c %s "$2/$key/page.html" 2>/dev/null)"
done < "$1"
echo done
