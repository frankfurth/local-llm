#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Engine arguments and environment from HeNryous/deepseek-v41-1017-dgx-spark and sudoingX/dgx-spark-deepseek-v41
# (both Apache-2.0); see NOTICE.
# DeepSeek-V4.1-Flash-1017, EXL3 2.75 bpw (HeNryous) on vLLM-EXL3, tensor parallel 2 over two DGX Spark.
#   bash start-rank.sh <0|1> check    read-only: checks every dependency and names what is missing (default)
#   bash start-rank.sh <0|1> jit      build the JIT kernels once per node before the first start (GPU must be free)
#   bash start-rank.sh <0|1> start    start rank 1 first, then rank 0 (rank 0 serves the API on 127.0.0.1:8888)
#   bash start-rank.sh 0 prune        cap the KV offload files at 40 GB, oldest first (hourly while serving)
#
# Profile = upstream recipe: HeNryous/deepseek-v41-1017-dgx-spark serve/serve_example.sh @ 382071728ce6
# (1M context, 8 slots, 3.5 GiB KV per rank, KV offload across both nodes) with the launcher environment of
# sudoingX/dgx-spark-deepseek-v41 scripts/launch/dsv41_tp2.sh @ cc59c360. Deviations: see README.md.
#
# Configuration (environment; host-specific values have no defaults):
#   PKG_DIR     package dir; PKG_DIR/cache is mounted as /root/.cache and must hold markov_top_tokens.json
#   MODEL_DIR   model view from prepare-views.sh (package files + engram shards 47/48), mounted as /model
#   IFACE, HCA  netdev and RDMA device of the QSFP link (e.g. enp1s0f1np1 / rocep1s0f1)
#   HEAD_IP     IPv4 of rank 0 on that link;  SELF_IP  IPv4 of this node on that link
#   IMAGE       default: the recipe's image v24 by digest (below)
#   ENGINE_ID   default dsv41-renek; names the shared-memory file of the KV offload
#   ENGRAM_DIR  optional: bind engram shards 47/48 from this local dir (when MODEL_DIR is a network mount)
#   FLUSHER     default: cache-flusher.sh next to this script
#   SUDO        default "sudo -n"; drop_caches and cleaning /dev/shm need root
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
rank=${1:?rank 0 or 1}
action=${2:-check}
[[ $rank == 0 || $rank == 1 ]] || { echo "rank must be 0 or 1" >&2; exit 2; }
[[ $action == check || $action == jit || $action == start || $action == prune ]] || { echo "unknown action $action" >&2; exit 2; }

image_ref=${IMAGE:-ghcr.io/henryous/deepseek-v41-1017-dgx-spark@sha256:a796b0515cf6245f95cd97e2f5d12d000e7d99ad475d53d4dc21a0bc9a68cc81}
markov_sha=0b6e71e638abd5abce2db433965bb5ff523cbbe92ed7ae54324a50ccaeffa19a
markov_url=https://raw.githubusercontent.com/sudoingX/dgx-spark-deepseek-v41/cc59c3609e8e671418f39eb92aa16b0e4f770b77/data/dspark/markov_top_tokens.json
# Fixed engine_id: vLLM names the CPU tier of the KV offload /dev/shm/vllm_offload_<engine_id>.mmap. Without
# it the name is a random UUID and leftovers of this server cannot be told apart from other runs.
engine_id=${ENGINE_ID:-dsv41-renek}
flusher=${FLUSHER:-$here/cache-flusher.sh}
pkg=${PKG_DIR:-}

if [[ $action == prune ]]; then   # delete oldest blocks first until at most 40 GB remain
  [[ -n $pkg ]] || { echo "PKG_DIR not set" >&2; exit 2; }
  find "$pkg/cache/kv_offload" -type f -printf '%T@ %s %p\n' 2>/dev/null | sort -rn |
    awk '{sum += $2; if (sum > 40e9) print $3}' | xargs -r ${SUDO-sudo -n} rm -f
  exit 0
fi

# --- dependency check: collect everything that is missing, then report it at once ---------------------
missing=()
for v in PKG_DIR MODEL_DIR IFACE HCA HEAD_IP SELF_IP; do
  [[ -n ${!v:-} ]] || missing+=("environment variable $v")
done
markov=${pkg:-/nonexistent}/cache/markov_top_tokens.json
if [[ ! -s $markov ]]; then
  missing+=("markov_top_tokens.json in \$PKG_DIR/cache (download $markov_url, SHA-256 $markov_sha)")
elif [[ $(sha256sum "$markov" | cut -d' ' -f1) != "$markov_sha" ]]; then
  missing+=("markov_top_tokens.json in \$PKG_DIR/cache has the wrong SHA-256 (expected $markov_sha)")
fi
[[ -n ${MODEL_DIR:-} && -d ${MODEL_DIR:-/nonexistent} ]] || missing+=("model view MODEL_DIR (build it with prepare-views.sh)")
[[ -x $flusher ]] || missing+=("cache flusher $flusher")
image=
if ! command -v docker >/dev/null; then
  missing+=("docker")
elif ! image=$(docker image inspect --format '{{.Id}}' "$image_ref" 2>/dev/null); then
  missing+=("image $image_ref (docker pull it, or load the package from renek_fetch.py image)")
fi
gid=
if [[ -n ${IFACE:-} && -n ${HCA:-} ]]; then   # RoCE v2 GID that belongs to the IPv4 of IFACE
  gid=$(want=$(ip -4 -o addr show "$IFACE" 2>/dev/null | awk '{print $4}' | cut -d/ -f1)
    [[ -n $want ]] || exit 0
    hex=$(printf '%02x%02x%02x%02x' $(tr '.' ' ' <<<"$want")); P=/sys/class/infiniband/$HCA/ports/1
    for i in $(seq 0 15); do [[ $(cat "$P/gid_attrs/types/$i" 2>/dev/null) == *v2* ]] || continue
      [[ $(cat "$P/gids/$i" 2>/dev/null) == *ffff:${hex:0:4}:${hex:4:4}* ]] && { echo "$i"; break; }; done)
  [[ -n $gid ]] || missing+=("RoCE v2 GID for the IPv4 address of $IFACE on $HCA")
fi
if [[ -n ${MODEL_DIR:-} && -n $pkg && -d ${MODEL_DIR:-/nonexistent} ]]; then
  PKG_DIR=$pkg VIEW_DIR=$MODEL_DIR bash "$here/prepare-views.sh" verify || missing+=("complete model view (prepare-views.sh verify failed)")
fi
if (( ${#missing[@]} )); then
  printf 'missing: %s\n' "${missing[@]}" >&2
  exit 1
fi
gpu_apps=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null || true)
if [[ $action == check ]]; then
  echo "rank $rank ready: image ${image:7:12}, GID $gid, view $MODEL_DIR, GPU ${gpu_apps:-free}; nothing started"
  exit 0
fi
[[ -z $gpu_apps ]] || { echo 'GPU busy: no JIT, no start' >&2; exit 1; }

if [[ $action == jit ]]; then   # before loading weights, otherwise OOM and a dead lock file are likely
  exec docker run --rm --gpus all -v "$pkg/cache:/root/.cache" -e TORCH_EXTENSIONS_DIR=/root/.cache/torch_extensions \
    -e MAX_JOBS=4 -e EXL3_SMOE_FLAGS=-DSMOE_RUNFLAGS=1 --entrypoint python3 "$image" \
    -c 'from vllm_exl3_moe import tf_experts as t, mrow, rdma, mhc, router, smoe, l2pf; t._ext(); mrow.ext(); rdma.ext(); mhc.ext(); router.ext(); smoe.ext(); l2pf.ext()'
fi

# GB10: CUDA does not release page cache; flush before loading and keep it small while loading.
sync; echo 3 | ${SUDO-sudo -n} tee /proc/sys/vm/drop_caches >/dev/null
${SUDO-sudo -n} rm -f -- "/dev/shm/vllm_offload_$engine_id.mmap" "/dev/shm/vllm_offload_${engine_id}"_dp*.mmap
mkdir -p "$pkg/cache/kv_offload"
RUNTIME_S=2400 setsid nohup bash "$flusher" > "$pkg/cache-flusher.log" 2>&1 < /dev/null &

engram_binds=()
if [[ -n ${ENGRAM_DIR:-} ]]; then
  for f in model-00047-of-00048.safetensors model-00048-of-00048.safetensors; do
    engram_binds+=(-v "$ENGRAM_DIR/$f:/model/$f:ro")
  done
fi
env_list=(
  # recipe defaults (dsv41_tp2.sh RECIPE_ENV); DOCKER_ENV below overrides equal keys
  VLLM_EXL3_MOE_PARALLEL_GROUPS=1 EXL3_MOE_COOP_WIDE=1 EXL3_INT8_GEMV=0 VLLM_DSPARK_DEPTH_POLICY=conf
  VLLM_DSPARK_DRAFT_MS=0 VLLM_DSPARK_MARKOV_CACHE=/root/.cache/markov_top_tokens.json EXL3_L2PF=attn,moe,next
  EXL3_RDMA_AR=1 VLLM_SHORT_CTX_BOUNDS=512,1025 EXL3_ROUTER=1 EXL3_L2PF_HC=1 VLLM_DSPARK_LOCAL_ARGMAX=1
  EXL3_SMOE_FLAGS=-DSMOE_RUNFLAGS=1 VLLM_DSV41_MHC_OVERLAP=1 VLLM_ENGRAM_DISK_SPIN_MS=1000 EXL3_MROW_GROUPED=1
  VLLM_EXL3_MOE_TF_PROMPT=1 TORCH_EXTENSIONS_DIR=/root/.cache/torch_extensions
  # serve_example.sh DOCKER_ENV; RDMA device set to the single rail we use
  NCCL_MIN_NCHANNELS=4 NCCL_MAX_NCHANNELS=4 VLLM_DSPARK_ROUND_MS=33.26,36.33,38.91,42.23,46.03,48.15
  VLLM_PREFILL_EVERY_N_STEPS=100000 VLLM_PREFILL_THROTTLE_MIN_PRIO=5 VLLM_SPARSE_INDEXER_MAX_LOGITS_MB=128
  EXL3_RDMA_DEVICES=$HCA NCCL_PROTO=^LL128 NCCL_CUMEM_ENABLE=0 NCCL_CUMEM_HOST_ENABLE=0
  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True VLLM_INDEXER_TP_SHARD_MIN_ROWS=2048 EXL3_RDMA_CPU=14
  EXL3_RDMA_AG=1 EXL3_RDMA_AG_MAX_KB=3072 VLLM_EXL3_HEAD_MROW=1 EXL3_HEAD_MROW_MAX_ROWS=8
  VLLM_EXL3_MROW_MAX_ROWS=32 EXL3_MROW32_VARIANT=ring EXL3_MROW32_MIN_ROWS=9 VLLM_MOE_GATE_FIRST=1
  VLLM_EXL3_MOE_SMOE_SHARED=1 VLLM_DSV41_MHC_FUSED_POST=2 VLLM_DSV41_MHC_OVERLAP_MAX_TOKENS=24
  VLLM_DSV41_ADAPTIVE_K=1 VLLM_DSV41_AK_MARGIN=1.0 VLLM_DSV41_AK_MIN=2 VLLM_DSV41_AK_HI=1.6 VLLM_DSV41_AK_MAX_REQS=4
  VLLM_DSV41_KV_PAIR=3 VLLM_DSV41_KV_SWA_FILL=1 VLLM_DSV41_INDEXER_DEFER=1 VLLM_EXL3_MOE_SPLIT_MAX_TOKENS=63
  EXL3_CPU_PIN=5-9,15-19 VLLM_DSV41_MARKOV_FUSED=1 VLLM_DSV41_VOR_FUSED=1 VLLM_DSV41_BG_DEPTH=0
  VLLM_DSV41_BG_PAUSE_PRIO=10 VLLM_DSV41_FG_WAIT_THROTTLE=1 VLLM_DSV41_BG_LPT_SOLO=1 VLLM_DSV41_REPLAY_SKIP=1
  VLLM_DSV41_ENGRAM_LOOKAHEAD=4096 VLLM_INDEXER_PREFILL_BUFFER_FACTOR=4 VLLM_DSV41_DROP_MTP_BUFFER=1
  VLLM_EXL3_TF_PROMPT_TRANSIENT=1 VLLM_EXL3_TF_PROMPT_ALIAS=1
  VLLM_DSV41_KV_CRC=1 VLLM_DSV41_OFFLOAD_EXPANDABLE_OK=1 VLLM_DSV41_OFFLOAD_MULTINODE=1
  VLLM_DSV41_OFFLOAD_LOAD_FRACTION=0.45 VLLM_DSV41_OFFLOAD_IO_CPUS=0-4,10-13
  # launcher environment (dsv41_tp2.sh launch)
  NCCL_IB_HCA=$HCA NCCL_IB_GID_INDEX=$gid NCCL_IB_DISABLE=0 NCCL_NET=IB NCCL_SOCKET_IFNAME=$IFACE
  GLOO_SOCKET_IFNAME=$IFACE TP_SOCKET_IFNAME=$IFACE VLLM_HOST_IP=$SELF_IP VLLM_EXECUTE_MODEL_TIMEOUT_SECONDS=1800
  VLLM_ALLOW_LONG_MAX_MODEL_LEN=1 VLLM_DISABLED_KERNELS=FlashInferCutlassMxfp8LinearKernel HF_HUB_OFFLINE=1
)
envs=(); for kv in "${env_list[@]}"; do envs+=(-e "$kv"); done
args=(serve /model --served-model-name DeepSeek-V4.1-Flash-1017 --host 127.0.0.1 --port 8888
  --tensor-parallel-size 2 --nnodes 2 --node-rank "$rank" --master-addr "$HEAD_IP" --master-port 25000
  --gpu-memory-utilization 0.86 --max-model-len 1048576 --max-num-seqs 8 --max-num-batched-tokens 4096
  --kv-cache-memory-bytes 3758096384 --load-format auto
  --engram-config '{"cpu_offload":true,"dp_shared_memory":false,"disk_offload":true,"disk_threads":256}'
  --compilation-config '{"cudagraph_mode":"FULL_DECODE_ONLY"}' --kernel-config '{"enable_flashinfer_autotune":false}'
  --enable-auto-tool-choice --tool-call-parser deepseek_v41 --reasoning-parser deepseek_v41
  --speculative-config '{"method":"dspark","num_speculative_tokens":5,"num_speculative_tokens_per_batch_size":[[1,4,5],[5,8,3]]}'
  --limit-mm-per-prompt '{"image":4}' --mm-processor-cache-gb 0 --long-prefill-token-threshold 512
  --scheduling-policy priority --enable-prompt-tokens-details
  --kv-transfer-config '{"kv_connector":"OffloadingConnector","kv_role":"kv_both","engine_id":"'"$engine_id"'","kv_connector_extra_config":{"spec_name":"TieringOffloadingSpec","cpu_bytes_to_use":268435456,"secondary_tiers":[{"type":"fs","root_dir":"/root/.cache/kv_offload","n_read_threads":8,"n_write_threads":4}]}}'
  --default-chat-template-kwargs '{"thinking":false}')
[[ $rank == 0 ]] || args+=(--headless)
docker run -d --name "renek-r$rank" --restart no --network host --ipc host --shm-size 64g --gpus all \
  --device /dev/infiniband --ulimit memlock=-1 --ulimit stack=67108864 --memory 118g --memory-swap 118g \
  --oom-score-adj 1000 -v "$MODEL_DIR:/model:ro" "${engram_binds[@]}" -v "$pkg/cache:/root/.cache" \
  "${envs[@]}" --entrypoint vllm "$image" "${args[@]}"
