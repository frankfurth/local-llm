# Recipe: Qwen4-35B-A3B NVFP4 (GBNetwork) with the DFlash2 drafter on vLLM `main` (one Spark)

Results: [`../../results/qwen4-35b-a3b-nvfp4-dflash2.md`](../../results/qwen4-35b-a3b-nvfp4-dflash2.md). Hardware: [`../../hardware.md`](../../hardware.md) (node 2).
Same image, weights and flags as the MTP run, [`../qwen4-35b-a3b-nvfp4-mtp/`](../qwen4-35b-a3b-nvfp4-mtp/README.md);
only the speculative decoding differs.

## Components

| Component | Pin | Public source |
|---|---|---|
| Image, weights, template | as in the [MTP recipe](../qwen4-35b-a3b-nvfp4-mtp/README.md#components) | |
| Drafter | `RadixArk/Qwen4-35B-A3B-Dflash2` @ `162f0a55c9d0649a91eaf7d4514df15f6c5c95c8` (790 MB; block size 8, target layers 19/23/27/31/35) | Hugging Face |
| Recipe | our own: the MTP recipe with the drafter in place of the MTP head | this file |

**What the drafter is:** an SGLang artifact. Its model card evaluates it against RadixArk's own NVFP4 target
(`RadixArk/Qwen4-35B-A3B-NVFP4`), with thinking on, block verification and 8 verified tokens per step on a GB300, and
reports 2.8 to 5.8 accepted tokens per step depending on dataset and sampling. We run it against another quantization,
without thinking, in vLLM, on GB10.

vLLM's DFlash support ([#72364](https://github.com/vllm-project/vllm/pull/72364)) needs to know which hidden state of the
target feeds the drafter (`aux_hidden_state`: `hc_mean` or `hc_mix`). The model card does not say. We ran both;
`hc_mix` accepts more tokens.

**Not fully reproducible:**
- **quantization**: as in the MTP recipe.
- **drafter settings**: there is no upstream vLLM recipe for this drafter; the tap and the 7 draft tokens are our
  choice.

## Start

As in the [MTP recipe](../qwen4-35b-a3b-nvfp4-mtp/README.md#start), with the drafter mounted and the last flag replaced:

```bash
  -v <DRAFTER_DIR>:/models/dflash2:ro \
  ...
  --hf-overrides '{"aux_hidden_state":"hc_mix"}' \
  --speculative-config '{"method":"dflash","model":"/models/dflash2","num_speculative_tokens":7}'
```

- `<DRAFTER_DIR>` holds the drafter; `hc_mean` instead of `hc_mix` for the second variant.
- Measured: KV pool 1.43 M tokens, 1.91 accepted tokens per step with `hc_mix`,
  1.59 with `hc_mean`.

## Third-party numbers

The recipe for the MTP run reports, for a third-party patched image with this drafter and 3 draft tokens, 66 → 76
tok/s in a single stream and 103–118 tok/s on a live coding answer
([LowKey88 README @ `2e6f42d`](https://github.com/LowKey88/Qwen4-35B-A3B-NVFP4-DGX-Spark/blob/2e6f42d83667894aa1b3ac7f09fa42dbbd6fb694/README.md)).
We did not reproduce such numbers with stock vLLM `main`.
