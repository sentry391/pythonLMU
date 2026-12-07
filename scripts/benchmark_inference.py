"""Offline LSTM inference benchmark. No LMU, OBS, training or user models."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import statistics
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from autopilot.inference_policy import InferenceMeasurement, recommend


def measure(run, samples, repeat):
    for x in samples:
        run(x)
    timings = []
    for i in range(repeat):
        x = samples[i % len(samples)]
        start = time.perf_counter_ns()
        run(x)
        timings.append((time.perf_counter_ns() - start) / 1e6)
    return statistics.median(timings), sorted(timings)[int(0.95 * (len(timings) - 1))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device-id", type=int, action="append",
                        help="DirectML adapter index, repeat to compare adapters")
    parser.add_argument("--cpu-only", action="store_true")
    parser.add_argument("--require-gpu", action="store_true",
                        help="Fail if no GPU actually executes model nodes")
    parser.add_argument("--iterations", type=int, default=200)
    parser.add_argument("--output", type=Path, default=Path("inference_benchmark.json"))
    parser.add_argument("--fixture", type=Path, help="Export validated synthetic model and reference outputs")
    args = parser.parse_args()
    if not 30 <= args.iterations <= 2000 or any(i < 0 for i in args.device_id or []):
        parser.error("Use 30–2000 iterations and nonnegative adapter IDs")
    if args.cpu_only and args.require_gpu:
        parser.error("Conflicting device requirements")
    import numpy as np
    import torch
    import onnxruntime as ort
    from autopilot.lstm_predictor import LSTMModel

    torch.set_num_threads(1)
    torch.manual_seed(42)
    model = LSTMModel().cpu().eval()
    # Export all six sporting heads, not just one convenient output.
    class ExportModel(torch.nn.Module):
        def forward(self, x):
            return self.network(x)[:6]
    wrapper = ExportModel()
    wrapper.network = model
    rng = np.random.default_rng(42)
    samples = [rng.normal(size=(1, 30, 32)).astype(np.float32) for _ in range(8)]
    def torch_run(x):
        with torch.inference_mode():
            return [y.numpy() for y in wrapper(torch.from_numpy(x))]
    reference = [torch_run(x) for x in samples]
    med, p95 = measure(torch_run, samples, args.iterations)
    cpu = InferenceMeasurement("cpu", med, p95, True)
    candidates, records = [], []
    names = ["position", "overtake", "incident", "pace", "battle", "pit"]
    with tempfile.TemporaryDirectory(prefix="lmu-inference-") as tmp:
        path = Path(tmp) / "model.onnx"
        torch.onnx.export(wrapper, torch.from_numpy(samples[0]), str(path),
                          input_names=["sequence"], output_names=names,
                          opset_version=17, dynamo=False)
        def session(provider, index=None, profile=False):
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1
            opts.inter_op_num_threads = 1
            opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            opts.enable_mem_pattern = False
            opts.enable_profiling = profile
            opts.profile_file_prefix = str(Path(tmp) / "ort")
            providers = [provider] if index is None else [
                (provider, {"device_id": str(index)}), "CPUExecutionProvider"]
            sess = ort.InferenceSession(str(path), sess_options=opts, providers=providers)
            sess.disable_fallback()
            if provider not in sess.get_providers():
                raise RuntimeError("Requested provider not active")
            return sess
        def compare(sess):
            for x, expected in zip(samples, reference):
                actual = sess.run(names, {"sequence": x})
                if len(actual) != len(expected) or not all(
                    a.shape == b.shape and np.isfinite(a).all()
                    and np.allclose(a, b, rtol=1e-3, atol=1e-4)
                    for a, b in zip(actual, expected)):
                    return False
            return True
        cpu_session = session("CPUExecutionProvider")
        if not compare(cpu_session):
            raise RuntimeError("ONNX CPU output differs from PyTorch")
        if args.fixture is not None:
            import shutil
            args.fixture.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, args.fixture / "model.onnx")
            np.savez_compressed(args.fixture / "reference.npz", samples=np.stack(samples),
                                **{name: np.stack([r[i] for r in reference])
                                   for i, name in enumerate(names)})
        m, p = measure(lambda x: cpu_session.run(names, {"sequence": x}), samples, args.iterations)
        records.append({"device": "onnx-cpu", "median_ms": m, "p95_ms": p, "parity_ok": True})
        if not args.cpu_only and "DmlExecutionProvider" in ort.get_available_providers():
            for idx in dict.fromkeys(args.device_id or [0]):
                device = f"directml:{idx}"
                try:
                    prof = session("DmlExecutionProvider", idx, True)
                    ok = compare(prof)
                    events = json.loads(Path(prof.end_profiling()).read_text(encoding="utf-8"))
                    # Provider registration is not proof of GPU execution.
                    nodes = {e.get("name") for e in events if e.get("cat") == "Node"
                             and e.get("args", {}).get("provider") == "DmlExecutionProvider"}
                    cpu_nodes = {e.get("name") for e in events if e.get("cat") == "Node"
                                 and e.get("args", {}).get("provider") == "CPUExecutionProvider"}
                    del prof
                    sess = session("DmlExecutionProvider", idx)
                    ok = ok and compare(sess)
                    m, p = measure(lambda x: sess.run(names, {"sequence": x}), samples, args.iterations)
                    result = InferenceMeasurement(device, m, p, ok, len(nodes))
                    candidates.append(result)
                    records.append({**asdict(result), "cpu_nodes": len(cpu_nodes)})
                    del sess
                except Exception as exc:
                    records.append({"device": device, "error": str(exc)})
        report = {"scope": "synthetic offline inference only", "torch": torch.__version__,
                  "onnxruntime": ort.__version__, "available_providers": ort.get_available_providers(),
                  "baseline": asdict(cpu), "comparisons": records,
                  "offline_recommendation": recommend(cpu, candidates),
                  "live_control_enabled": False, "training_device": "cpu"}
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if args.require_gpu and not any(m.parity_ok and m.accelerated_nodes > 0 for m in candidates):
        raise SystemExit("No verified GPU execution")


if __name__ == "__main__":
    main()
