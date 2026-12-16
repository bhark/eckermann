#!/usr/bin/env bash
# Run inside shell.nix, keeping training dependencies out of the guest.
set -eu
cd "$(dirname "$0")"
D=/data/eckermann/computer-use
export HF_HUB_OFFLINE=1 HF_HOME="$D/downloads/hf"
export PYTHONPATH="$D/downloads/fit:$D/downloads/box519"
export LD_LIBRARY_PATH="/run/opengl-driver/lib:${POINTER_LIBS:?enter shell.nix first}"
export TRITON_LIBCUDA_PATH=/run/opengl-driver/lib TRITON_CACHE_DIR="$D/downloads/triton"
export OMP_NUM_THREADS=3
exec "$D/downloads/dexter/src/server/.venv/bin/python" "$@"
