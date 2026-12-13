"""Standalone, offline ONNX LSTM hardware diagnostic."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

import numpy as np
import onnxruntime as ort

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "autopilot"))
from inference_policy import InferenceMeasurement, recommend
from hardware_inventory import graphics_inventory, candidate_indices, cpu_name

ROOT = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
HEADS = ("position", "overtake", "incident", "pace", "battle", "pit")


def measure(run, samples, iterations):
    for x in samples:
        run(x)
    timings = []
    for i in range(iterations):
        start = time.perf_counter_ns()
        run(samples[i % len(samples)])
        timings.append((time.perf_counter_ns() - start) / 1e6)
    return statistics.median(timings), sorted(timings)[int(.95 * (len(timings) - 1))]


def evaluate(fixture, device, iterations):
    with np.load(fixture / "reference.npz", allow_pickle=False) as data:
        samples = data["samples"]
        expected = [data[h] for h in HEADS]
    if samples.shape != (8, 1, 30, 32):
        raise ValueError("Unexpected synthetic fixture shape")
    provider = "CPUExecutionProvider" if device == "cpu" else "DmlExecutionProvider"
    providers = [provider] if device == "cpu" else [(provider, {
        "device_id": device.split(":")[1]}), "CPUExecutionProvider"]
    if provider not in ort.get_available_providers():
        raise RuntimeError("Provider unavailable: " + provider)
    with tempfile.TemporaryDirectory(prefix="lmu-ort-") as tmp:
        def make(profile=False):
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1
            opts.inter_op_num_threads = 1
            opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            opts.enable_mem_pattern = False
            opts.enable_profiling = profile
            opts.profile_file_prefix = str(Path(tmp) / "trace")
            sess = ort.InferenceSession(str(fixture / "model.onnx"), sess_options=opts,
                                        providers=providers)
            sess.disable_fallback()
            if provider not in sess.get_providers():
                raise RuntimeError("Provider did not initialize")
            return sess
        def run(sess, x):
            return sess.run(list(HEADS), {"sequence": x})
        def parity(sess):
            for i, x in enumerate(samples):
                outputs = run(sess, x)
                if len(outputs) != len(HEADS) or not all(
                    a.shape == b[i].shape and np.isfinite(a).all()
                    and np.allclose(a, b[i], rtol=1e-3, atol=1e-4)
                    for a, b in zip(outputs, expected)):
                    return False
            return True
        nodes = set()
        cpu_nodes = set()
        ok = True
        if device != "cpu":
            prof = make(True)
            ok = parity(prof)
            trace = Path(prof.end_profiling())
            events = json.loads(trace.read_text(encoding="utf-8"))
            for event in events:
                if event.get("cat") == "Node":
                    target = event.get("args", {}).get("provider")
                    if target == "DmlExecutionProvider":
                        nodes.add(event.get("name"))
                    elif target == "CPUExecutionProvider":
                        cpu_nodes.add(event.get("name"))
            del prof
        sess = make()
        ok = ok and parity(sess)
        m, p = measure(lambda x: run(sess, x), samples, iterations)
        del sess
        return {**asdict(InferenceMeasurement(device, m, p, ok, len(nodes))),
                "cpu_nodes_profiled": len(cpu_nodes)}


def child_command(args, device, path):
    cmd = [sys.executable]
    if not getattr(sys, "frozen", False):
        cmd.append(str(Path(__file__).resolve()))
    return cmd + ["--worker", device, "--fixture", str(args.fixture.resolve()),
                  "--iterations", str(args.iterations), "--output", str(path)]


def isolated(args, device, path):
    try:
        proc = subprocess.run(child_command(args, device, path), capture_output=True,
                              text=True, errors="replace", timeout=90)
        if proc.returncode != 0:
            return {"device": device, "error": (proc.stderr or proc.stdout)[-2000:],
                    "exit_code": proc.returncode}
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("device") != device:
            raise ValueError("Unexpected worker device")
        return data
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return {"device": device, "error": str(exc)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=ROOT / "fixture")
    parser.add_argument("--output", type=Path, default=ROOT / "inference_benchmark.json")
    parser.add_argument("--iterations", type=int, default=200)
    parser.add_argument("--device-id", action="append", type=int)
    parser.add_argument("--cpu-only", action="store_true")
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 30 <= args.iterations <= 2000 or any(not 0 <= i <= 15 for i in args.device_id or []):
        parser.error("Use 30–2000 iterations and adapter IDs 0–15")
    if args.worker:
        data = evaluate(args.fixture, args.worker, args.iterations)
        args.output.write_text(json.dumps(data), encoding="utf-8")
        return
    inventory = graphics_inventory()
    with tempfile.TemporaryDirectory(prefix="lmu-hardware-") as tmp:
        tmp = Path(tmp)
        cpu = isolated(args, "cpu", tmp / "cpu.json")
        results = []
        if not args.cpu_only and cpu.get("parity_ok"):
            for i in candidate_indices(inventory, args.device_id):
                print(f"Testing DirectML adapter {i}...", flush=True)
                results.append(isolated(args, f"directml:{i}", tmp / f"gpu{i}.json"))
        def measurement(r):
            return InferenceMeasurement(**{k: r[k] for k in (
                "device", "median_ms", "p95_ms", "parity_ok", "accelerated_nodes")})
        valid = [measurement(r) for r in results if "error" not in r]
        selected = recommend(measurement(cpu), valid) if cpu.get("parity_ok") else "cpu"
        report = {"scope": "synthetic offline ONNX inference; not a live benchmark",
                  "schema_version": 2, "hardware": {"cpu": cpu_name(), "graphics": inventory},
                  "baseline_engine": "ONNX Runtime CPU", "onnxruntime": ort.__version__,
                  "available_providers": ort.get_available_providers(), "baseline": cpu,
                  "comparisons": results, "offline_recommendation": selected,
                  "live_control_enabled": False, "training_device": "cpu"}
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        if not cpu.get("parity_ok"):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
