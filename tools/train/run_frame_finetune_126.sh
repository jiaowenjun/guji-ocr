#!/usr/bin/env bash
# Frozen experiment snapshot; invoke after copying code and prepared work/ files.
set -euo pipefail
training_root=/home/tantra/workspace/guji-frame-training
experiment_root="${1:-$training_root/experiments/ft60-lr1e4-960-v2}"
cd "$experiment_root"
exec 9>"$training_root/.training.lock"
flock -n 9 || { echo 'Another frame training job holds the lock' >&2; exit 75; }
export YOLO_CONFIG_DIR="$training_root/var/ultralytics-settings"
export OMP_NUM_THREADS=4
export OPENBLAS_NUM_THREADS=1
export MKL_THREADING_LAYER=GNU
trap 'result=$?; echo "$result" > work/runner.exitcode' EXIT
"$training_root/.venv/bin/python" tools/train/finetune_frame.py train \
  --work work \
  --data "$training_root/var/kangxi-frame-full-v1" \
  --original "$training_root/var/kangxi-frame-full-v1/annotations.json" \
  --weights "$training_root/var/runs/full867-smoothl1-960-ddp-v2/weights/best.pt" \
  --device 0,1 > work/train.log 2>&1
