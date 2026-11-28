#!/usr/bin/env bash
set -euo pipefail

ids_root=/home/tantra/workspace/ids-image-to-ids
python_bin=/home/tantra/workspace/guji-frame-training/.venv/bin/python
run_name=weak45-dualencoder-20261128-v1
run_dir="$ids_root/runs/$run_name"
log_file="$ids_root/logs/$run_name.log"

mkdir -p "$ids_root/logs" "$ids_root/runs"
exec 9>"$ids_root/ids-retrieval.lock"
flock -n 9 || { echo 'An IDS retrieval job already holds the lock' >&2; exit 75; }
[[ ! -e "$run_dir" ]] || { echo "Run already exists: $run_dir" >&2; exit 73; }

export CUDA_VISIBLE_DEVICES=0,1
export OMP_NUM_THREADS=4
export OPENBLAS_NUM_THREADS=1
trap 'result=$?; printf "%s\n" "$result" > "$ids_root/logs/$run_name.exitcode"' EXIT

"$python_bin" "$ids_root/scripts/ids_retrieval.py" \
  --pairs "$ids_root/data/ids-scan-pairs" \
  --references "$ids_root/data/ids-reference" \
  --run-dir "$run_dir" \
  --epochs 20 --batch-size 64 --negatives 256 --mlm-epochs 1 \
  --image-size 128 --embedding-dim 256 --eval-every 5 \
  --eval-batch-size 64 --workers 4 --verify-images --evaluate-initial \
  2>&1 | tee "$log_file"
