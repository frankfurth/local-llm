# Hardware: two DGX Spark, tensor parallel 2

| Item | Value |
|---|---|
| Nodes | 2 × NVIDIA DGX Spark (GB10 Grace Blackwell, 128 GB unified memory each) |
| Interconnect | one QSFP direct-attach cable between the two ConnectX-7 ports, no switch |
| Transport | RoCE (RDMA over Converged Ethernet), one rail; netdev MTU 9000, active RoCE MTU 4096 |
| Parallelism | tensor parallel 2 (one rank per node); rank 0 serves the HTTP API |
| Kernel | `6.17.0-1032-nvidia` |
| GPU driver | `580.173.02` |
| GPU clock | capped at 2200 MHz on both nodes (`nvidia-smi -lgc 300,2200`), 2184–2190 MHz observed under load; no clock lock |
| Default host settings | `vm.swappiness 60`, transparent huge pages `madvise` (enabled and defrag) |
| Storage | local NVMe per node; model weights read from local disk on both ranks |

Notes:

- The same two nodes ran all four candidates, one after the other, between 4 and 7 December 2026. Each
  candidate ran alone; containers of the other stacks were stopped.
- Some upstream recipes ask for a newer kernel/driver (`7.0.0-1019-nvidia` / `580.178.04` or newer) or for a
  fixed clock lock (2000 MHz). We kept the kernel, the driver and the 2200 MHz cap for every candidate, so
  all runs share the same platform. Each recipe lists these deviations.
- Host tunings beyond the defaults above (sysctl values, transparent huge pages `never`) were applied only
  where a candidate's recipe asks for them, only at runtime, and reverted afterwards. Which candidate ran
  with which tunings is in its recipe.
- An OOM guard (`earlyoom`, SIGTERM below 1 GiB available, SIGKILL below 0.5 GiB) ran during the DeepSeek
  runs (in the renek run only from about 17 minutes after the start). It never fired.
- CUDA toolkit versions live inside the container images; see each recipe's image pin.
- **DeepSeek-V4.1-Flash-1214 (15–19 December)** ran on the same two nodes after a kernel and driver update:
  `7.0.0-1027-nvidia`, driver `580.196.07`. The GPU clock cap was not re-checked after the update. In that run the
  worker read the checkpoint over a read-only network mount from the head; see its
  [recipe](recipes/deepseek-v41-1214-mia/README.md).
