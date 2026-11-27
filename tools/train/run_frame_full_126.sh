#!/usr/bin/env bash
# Run from the dedicated server workspace after exporting and verifying data.
set -euo pipefail
cd /home/tantra/workspace/guji-frame-training
export YOLO_CONFIG_DIR="$PWD/var/ultralytics-settings"
run_name=full867-smoothl1-960-ddp-v2
trap 'result=$?; echo "$result" > "logs/${run_name}.exitcode"' EXIT
.venv/bin/python train_frame.py \
  --data var/kangxi-frame-full-v1/data.json \
  --weights var/yolo26n-pose.pt \
  --project var/runs --name "$run_name" \
  --epochs 60 --batch 24 --imgsz 960 --device 0,1 --workers 2 \
  --nbs 24 --augment mild --save-period 10 --log-dir logs \
  > "logs/${run_name}.log" 2>&1
.venv/bin/python eval_frame.py \
  --run "var/runs/${run_name}" \
  --data var/kangxi-frame-full-v1 \
  --annotations var/kangxi-frame-full-v1/annotations.json \
  --device 0 --imgsz 960 --end2end --select --evaluate \
  > "logs/${run_name}.geometry.log" 2>&1
