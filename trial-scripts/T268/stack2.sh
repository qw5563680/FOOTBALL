#!/bin/bash
# T268 新参考改法贴在各处看撞不撞；只在本地对象库里算，不动任何分支。用法：stack2.sh <SP> <diff> <仓库目录>
SP=$1; D=$2; cd "${3:?第三个参数写仓库目录}"; export GIT_INDEX_FILE=$SP/tk268/idx2
MAIN=344f80f0467649a6bebaf7774aeef5025809ee9f; EIGHT=86cb0043c9f5062d4cea77211e6ade097688c139; TWELVE=1b769312154ad2feb41377506fa8404b127b0240
ap() { git read-tree $1 && git apply --cached $2 2>$SP/tk268/err2; }
for t in "主干 $MAIN" "八张 $EIGHT" "十二张 $TWELVE"; do set -- $t; ap $2 $D && echo "$1 贴得上 $(git write-tree)" || echo "$1 贴不上：$(head -2 $SP/tk268/err2 | tr '\n' ' ')"; done
for n in 562 563 564 566 572 573 575 577 578 579 580 582 583 585 586 587; do
  T=$(git merge-tree --write-tree $MAIN refs/tmp/p$n) || { echo "#$n 和主干自己就撞"; continue; }
  ap $T $D && echo -n "#$n 行；" || echo "#$n 贴不上：$(head -2 $SP/tk268/err2 | tr '\n' ' ')"
done; echo
ap $EIGHT $D; ME=$(git write-tree)
for d in tk2162/src.diff tk259/src.diff nextm/src.diff nat7/src.diff tk260/rvw/src.diff tk264/ticket/src.diff tk263d/ticket/src.diff tk265/src.diff tk266/src.diff; do
  [ -f $SP/$d ] || { echo "$d 没这个文件"; continue; }
  ap $EIGHT $SP/$d && P=底上行 || P=底上就不行
  ap $ME $SP/$d && echo "$d $P，叠本单行" || echo "$d $P，叠本单不行：$(head -2 $SP/tk268/err2 | tr '\n' ' ')"
done
