# Local STT enablement — Owner Decision A

**Date:** 2026-08-19
**Scope:** project virtual environment only. No global install.

## Install

```
C:\Users\farha\OpenMontage\.venv\Scripts\python.exe -m pip install faster-whisper
```

| Package | Version | Note |
|---|---|---|
| `faster-whisper` | **1.2.1** | the tool's declared dependency (`python:faster_whisper`) |
| `ctranslate2` | 4.8.1 | inference runtime; authoritative for device selection |
| `tokenizers` | 0.23.1 | transitive |
| `huggingface-hub` | 1.28.0 | model download/cache |
| `hf-xet` | 1.6.0 | transitive |
| `av` | 18.1.0 | transitive (audio decode) |
| `filelock` / `fsspec` / `tqdm` / `setuptools` | 3.32.3 / 2026.7.0 / 4.70.0 / 84.0.0 | transitive |

No existing package was upgraded or removed. No paid or cloud STT provider was
added; `azure_stt` remains unavailable and unused.

## Hardware inspected

| | |
|---|---|
| CPU | Intel Core i7-12700 — 12 cores / 20 logical |
| RAM | 15.7 GB |
| GPU | NVIDIA GeForce RTX 3060, 12 GB VRAM, driver 581.57, CUDA 13.0 reported by `nvidia-smi` |

## CUDA acceleration: **NOT genuinely available**

The capability query is misleading and must not be trusted on its own:

```
ctranslate2.get_cuda_device_count()          -> 1
ctranslate2.get_supported_compute_types(cuda)-> {float16, int8_float16, bfloat16, float32, ...}
```

Both suggest CUDA works. Actually loading a model on `device="cuda"` fails:

```
RuntimeError: Library cublas64_12.dll is not found or cannot be loaded
```

The GPU and driver are present; the **CUDA 12 runtime libraries (cuBLAS, and cuDNN 9)
that CTranslate2 4.x links against are not installed**. Enabling GPU inference would
require installing `nvidia-cublas-cu12` + `nvidia-cudnn-cu12` (~1 GB of additional
packages) — a further dependency decision that was not part of Owner Decision A, so
it was not taken.

**This is handled correctly by the existing tool and needs no code change.**
`tools/analysis/transcriber.py` probes CUDA, drains the segment iterator inside the
fallback boundary so the missing-DLL error surfaces there, then falls back to
`cpu` / `int8` and records `gpu_fallback_reason` in its output.

## Model selection: `large-v3`, CPU, `int8`

Measured on this machine against 28.4 s of speech (`narration_mix.wav`), CPU `int8`:

| Model | Load (first run, cold) | Transcribe | Real-time factor | Cache size |
|---|---|---|---|---|
| `small` | 12.9 s | 4.0 s | 0.14× | 464 MB |
| `medium` | 33.4 s | 6.4 s | 0.23× | 1.5 GB |
| **`large-v3`** | 63.0 s | 11.9 s | **0.42×** | **2.9 GB** |

`0.42×` real time means a 40-minute lesson transcribes in roughly 17 minutes of CPU
time, and a 10-minute lesson in roughly 4 minutes. Model load is a one-off per
process once the weights are cached on disk.

**Reason for selecting `large-v3`:** technical speech in this domain is dense with
manufacturer names, model numbers, fault codes and component names, and a misheard
fault code is a safety problem rather than a typo. `large-v3` is the most accurate
locally-runnable option, and its measured cost is well inside practical for the first
validation. `medium` is the documented fallback if memory becomes a constraint;
nothing below `medium` is permitted for a real lesson.

| Field | Value |
|---|---|
| faster-whisper version | 1.2.1 |
| Model selected | `large-v3` (Systran/faster-whisper-large-v3) |
| Device / compute | `cpu` / `int8` (CUDA unavailable — see above) |
| Model cache | `C:\Users\farha\.cache\huggingface\hub\models--Systran--faster-whisper-<size>` |

Note: the HF cache warns that symlinks are unavailable on this machine, so cached
models occupy full size rather than being deduplicated. Harmless, but it is why four
model variants now occupy ~4.9 GB.

## Availability and smoke test

`Transcriber.get_status()` moved **UNAVAILABLE → AVAILABLE**. No source was modified
to achieve this; the status method simply imports `faster_whisper`.

Smoke test through the real tool (`tools/analysis/transcriber.py`), not a bare
library call:

```
input   projects/million-billion-trillion/assets/audio/s3.wav   (3.784 s)
model   tiny        device cpu        compute int8
gpu_fallback_reason  RuntimeError: Library cublas64_12.dll is not found or cannot be loaded
result  success=True   language=en   segments=1   words=6   wall 1.77 s
text    "1 billion seconds? Almost 32 years."
```

Word-level timestamps were returned, the CPU fallback engaged cleanly, and the
fallback reason was recorded rather than swallowed.
