#!/bin/bash
# 逐个下载每天那几班的原件包，核哈希，留下三个联赛的比赛，随手删包
SP=$1; R=repos/qw5563680/FOOTBALL; O=$SP/tk256/raw/three.jsonl; : > $O; cd /tmp
while IFS=$'\t' read -r tag name size sha; do
  id=$(awk -F'\t' -v n="$name" '$1==n {print $2}' $SP/tk256/raw/assets_$tag.tsv); [ -z "$id" ] && { echo "没找到 $name"; continue; }
  f=$SP/tk256/raw/tmp/a.zip
  gh api -H "Accept: application/octet-stream" "$R/releases/assets/$id" > $f 2>/dev/null || { echo "下载失败 $name"; continue; }
  [ "$(sha256sum $f | cut -d' ' -f1)" = "$sha" ] || { echo "哈希不符 $name"; continue; }
  echo "$name $(python3 -I $SP/tk256/raw_pages.py $f $O)"
done < $SP/tk256/raw/list.tsv
echo 完
