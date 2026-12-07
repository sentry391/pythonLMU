# Universal inference — experimental offline evaluation

One Full distribution remains the goal; CPU is the dependable fallback. DirectML
is a cross-vendor Windows inference provider in maintenance mode; a future
Windows ML provider can be evaluated behind the same policy. Training remains
on CPU. No change to director control, model deployment or published binaries.

## Windows 3.12 x64, separate environment
From the repository root on the distribution/windows-portable branch:

    py -3.12 -m venv .venv-inference
    .venv-inference\Scripts\python.exe -m pip install "torch>=2.6,<3" --index-url https://download.pytorch.org/whl/cpu
    .venv-inference\Scripts\python.exe -m pip install -r requirements-lite.txt onnx onnxruntime-directml
    .venv-inference\Scripts\python.exe scripts\benchmark_inference.py --device-id 0 --device-id 1

Adapter numbers are DirectML indices, not vendor names. Invalid adapters are
reported separately. Use --cpu-only for a CPU-only check or --require-gpu to
require evidence of actual accelerated model nodes. Do not mix the CPU and
DirectML ONNX Runtime packages in one environment.

The synthetic model uses the existing 32-feature, 30-step input shape, default
LSTM architecture and all six sporting outputs. It does not load user models,
access LMU, change settings, or control cameras. Results go to
inference_benchmark.json. Timings include input/output overhead, after warmup.
ONNX CPU parity is required before GPU comparison; GPU registration alone is
not sufficient, and mixed CPU/GPU execution is reported. An offline GPU
recommendation requires output agreement, GPU execution evidence and at least
20% lower p95 latency with lower median latency than PyTorch CPU. This is a
provisional threshold, not live automatic selection.

A hosted Windows runner checks CPU output parity and fallback policy; it
does not certify GPU acceleration. Actual adapter identity, VRAM/RAM, game FPS,
OBS dropped frames, live timing and recovery still require a physical machine.
Before integrating inference in the director, validate trained checkpoints,
batch sizes, failure isolation and load alongside LMU/OBS. No GPU training
support is implied.
