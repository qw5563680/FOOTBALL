#!/bin/bash
# 用法：fetch_wiki2.sh <输出目录> <清单文件：每行 语言 标题>；一页一页取，隔 80 秒；碰到 429 照它写的 Retry-After 等（没写就等 150 秒），同一页最多再要一次；只走 /wiki/ 路径
out=$1; list=$2; n=0
get() { curl -sS -m 60 -L -A "Mozilla/5.0 (compatible; research-reader)" -D "$out/.h" -G "https://$1.wikipedia.org/wiki/$2" --data-urlencode "action=raw" -o "$3" -w '%{http_code}'; }
while read -r lang title; do
  [ -z "$lang" ] && continue
  f="$out/${lang}_$(echo "$title" | tr '/ ' '__').txt"
  [ -s "$f" ] && continue
  for try in 1 2; do
    [ $n -gt 0 ] && sleep 80
    n=$((n+1)); code=$(get "$lang" "$title" "$f"); ra=$(grep -i '^retry-after' "$out/.h" | tail -1 | tr -d '\r' | awk '{print $2}')
    echo "$(date -u +%H:%M:%S) $code $(wc -c < "$f") $lang $title ${ra:+等 $ra}"
    [ "$code" = 200 ] && break
    [ "$code" = 404 ] && { mv "$f" "$f.404"; break; }
    rm -f "$f"; [ "$code" = 429 ] && [ $try = 1 ] && sleep "${ra:-150}"
  done
done < "$list"
echo 完
