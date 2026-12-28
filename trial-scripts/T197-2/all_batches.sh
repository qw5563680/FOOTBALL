#!/bin/bash
SP=$1; for f in $SP/tk1972/b_??; do [ $(df --output=avail /tmp | tail -1) -gt 1200000 ] || { echo "盘不够，停"; exit 1; }; $SP/tk1972/run_small.sh $SP $f $SP/tk1972/out_$(basename $f).txt 3; echo "$(basename $f) $(tail -2 $SP/tk1972/out_$(basename $f).txt | head -1 | cut -c1-100)"; done; echo 全部跑完
