#!/usr/bin/env bash
# Isolated continuation using the 30-page human-reviewed training-label snapshot.
set -euo pipefail
training_root=/home/tantra/workspace/guji-frame-training
experiment_root="$training_root/experiments/ft60-human30-lr1e4-960-v3"
data_root="$training_root/var/kangxi-frame-full-human30-v2"
source_annotations="$training_root/var/kangxi-frame-full-v1/annotations.json"
training_annotations="$data_root/annotations.json"
reviewed_annotations="$training_root/datasets/kangxi-gold/frame-geometry-eval-v1/annotations.json"
human_pages="$training_root/datasets/kangxi-gold/frame-geometry-human-v1/pages"
weights="$training_root/var/runs/full867-smoothl1-960-ddp-v2/weights/best.pt"
cd "$experiment_root"
exec 9>"$training_root/.training.lock"
flock -n 9 || { echo 'Another frame training job holds the lock' >&2; exit 75; }
export YOLO_CONFIG_DIR="$training_root/var/ultralytics-settings"
export OMP_NUM_THREADS=4
export OPENBLAS_NUM_THREADS=1
export MKL_THREADING_LAYER=GNU
trap 'result=$?; echo "$result" > work/runner.exitcode' EXIT
"$training_root/.venv/bin/python" "$experiment_root/tools/train/finetune_frame.py" train \
  --work work \
  --data "$data_root" \
  --original "$source_annotations" \
  --training-annotations "$training_annotations" \
  --reviewed "$reviewed_annotations" \
  --human-pages-dir "$human_pages" \
  --weights "$weights" \
  --device 0,1 > work/train.log 2>&1
