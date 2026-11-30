#!/usr/bin/env bash
set -euo pipefail

# One independent backbone experiment per physical GPU; never overwrites an existing run.
experiment_root=/home/tantra/workspace/ids-font-generation
python_bin=/home/tantra/workspace/guji-frame-training/.venv/bin/python
gpu=${1:?GPU index required}
backbone=${2:?Backbone required}
run_name=${3:?Unique run name required}
shift 3
[[ "$gpu" =~ ^[01]$ ]] || { echo 'Expected GPU 0 or 1' >&2; exit 64; }
[[ "$backbone" == resnet34 || "$backbone" == densenet121 ]] || exit 64
[[ "$run_name" =~ ^[a-zA-Z0-9_-]+$ ]] || exit 64
mkdir -p "$experiment_root/logs" "$experiment_root/runs" "$experiment_root/sources"
exec 9>"$experiment_root/gpu-$gpu.lock"
flock -n 9 || { echo "An IDS generation job holds GPU $gpu" >&2; exit 75; }
[[ ! -e "$experiment_root/runs/$run_name" && ! -e "$experiment_root/sources/$run_name" ]] || {
  echo "Run already exists: $run_name" >&2; exit 73;
}
used_mib=$(nvidia-smi -i "$gpu" --query-gpu=memory.used --format=csv,noheader,nounits)
[[ "$used_mib" -lt 256 ]] || { echo "GPU $gpu is occupied ($used_mib MiB)" >&2; exit 75; }
mkdir "$experiment_root/sources/$run_name"
cp "$experiment_root/scripts/ids_generation.py" "$experiment_root/sources/$run_name/ids_generation.py"
cp "$0" "$experiment_root/sources/$run_name/launcher.sh"
printf '%q ' "$python_bin" "$experiment_root/sources/$run_name/ids_generation.py" train \
  --data "$experiment_root/data/ids-font-planef-v1" --run-dir "$experiment_root/runs/$run_name" \
  --backbone "$backbone" "$@" > "$experiment_root/sources/$run_name/command.txt"
printf '\n' >> "$experiment_root/sources/$run_name/command.txt"
export CUDA_VISIBLE_DEVICES="$gpu"
export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1 PYTHONUNBUFFERED=1
trap 'result=$?; printf "%s\n" "$result" > "$experiment_root/logs/$run_name.exitcode"' EXIT
"$python_bin" "$experiment_root/sources/$run_name/ids_generation.py" train \
  --data "$experiment_root/data/ids-font-planef-v1" \
  --run-dir "$experiment_root/runs/$run_name" --backbone "$backbone" "$@" \
  2>&1 | tee "$experiment_root/logs/$run_name.log"
