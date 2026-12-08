#!/usr/bin/env bash
# Builds the model view for the renek recipe without copying weights: hard links to the verified
# package plus engram shards 47/48 of deepseek-ai/DeepSeek-V4.1-Flash-1017. File system only, no
# container, no GPU. Hard links need package, engram snapshot and view on the same file system.
#
#   PKG_DIR=... ENGRAM_DIR=... VIEW_DIR=... bash prepare-views.sh [create|verify]
#
#   PKG_DIR     package from `renek_fetch.py download` (weights/, manifest.json, PACKET_COMPLETE)
#   ENGRAM_DIR  directory holding model-00047-of-00048.safetensors and model-00048-of-00048.safetensors
#               (e.g. the Hugging Face snapshot of deepseek-ai/DeepSeek-V4.1-Flash-1017 @ 1bae0e10...)
#   VIEW_DIR    model view to create; mount it into the container as /model
# `verify` creates nothing; it checks every file size against manifest.json and the two engram sizes.
# A second node can read the same view over a read-only network mount and run only `verify`.
set -euo pipefail
pkg=${PKG_DIR:?PKG_DIR not set}
view=${VIEW_DIR:?VIEW_DIR not set}
mode=${1:-create}
[[ $mode == create || $mode == verify ]] || { echo "mode must be create or verify" >&2; exit 2; }
if [[ $mode == create ]]; then
  engram=${ENGRAM_DIR:?ENGRAM_DIR not set}
  [[ -s $pkg/PACKET_COMPLETE ]] || { echo 'package not completely verified (PACKET_COMPLETE missing)' >&2; exit 1; }
  mkdir -p "$view"
  (cd "$pkg/weights" && find . -type f ! -name '*.part' -printf '%P\n') | while read -r f; do
    mkdir -p "$view/$(dirname "$f")"
    [[ -e $view/$f ]] || ln "$pkg/weights/$f" "$view/$f"
  done
  for f in model-00047-of-00048.safetensors model-00048-of-00048.safetensors; do
    [[ -e $view/$f ]] || ln "$(readlink -f "$engram/$f")" "$view/$f"
  done
fi
# Compare with the manifest (sizes) and the engram sizes from the HF API @ 1bae0e10
python3 - "$view" "$pkg/manifest.json" <<'PY'
import json, sys
from pathlib import Path
view, manifest = Path(sys.argv[1]), Path(sys.argv[2])
if not manifest.exists():
    sys.exit(f'{manifest} missing')
files = json.loads(manifest.read_text())['files']
for f in files:
    p = view / f['name']
    if not p.exists() or p.stat().st_size != f['size']:
        sys.exit(f"view {view}: {f['name']} missing or wrong size")
engram = {'model-00047-of-00048.safetensors': 101535150936, 'model-00048-of-00048.safetensors': 101537926640}
for n, s in engram.items():
    p = view / n
    if not p.exists() or p.stat().st_size != s:
        sys.exit(f'view {view}: engram shard {n} missing or wrong size')
print(f'view {view}: {len(files)} package files + 2 engram shards, sizes match')
PY
