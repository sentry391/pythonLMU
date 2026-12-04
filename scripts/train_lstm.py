"""Train an experimental v2 LSTM candidate offline, never activate it live.

Only measurable future position change and pit entry are supervised.
Hold out entire circuits to keep overlapping windows and restarted sessions
from leaking into validation. Other network heads are not trained.
"""
import argparse
import json
import math
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import numpy as np
from loguru import logger

SEQ_LEN = 30
FEATURE_DIM = 32
MIN_SAMPLES = 100


def load_dataset(data_dir, include_metadata=False):
    """Read only finite, temporally valid v2 records with known outcomes."""
    X, y, groups, metadata = [], [], [], []
    seen = set()
    for path in sorted(Path(data_dir).glob("training_batch_*.json")):
        try:
            samples = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(samples, list):
                continue
        except (OSError, ValueError):
            logger.warning(f"Skipping invalid batch: {path}")
            continue
        for sample in samples:
            try:
                if sample["schema_version"] != 2:
                    continue
                track = sample["track"].strip().casefold()
                session_id = sample["session_id"]
                car_id = sample["car_id"]
                if not track or not session_id or not car_id:
                    continue
                seq = sample["sequence"]
                if len(seq) != SEQ_LEN:
                    continue
                times = np.asarray([f["game_time"] for f in seq], dtype=np.float64)
                values = np.asarray([f["feature_vector"] for f in seq], dtype=np.float32)
                if values.shape != (SEQ_LEN, FEATURE_DIM) or not np.isfinite(values).all():
                    continue
                if not np.isfinite(times).all() or not np.all((np.diff(times) >= 0.8) & (np.diff(times) <= 1.5)):
                    continue
                if not 27.0 <= times[-1] - times[0] <= 35.0:
                    continue
                outcome = sample["outcome"]
                horizon = float(outcome["horizon_seconds"])
                gain = float(outcome["position_change"])
                pit = outcome["pitted"]
                if not math.isfinite(gain) or not 10 <= horizon <= 12 or type(pit) is not bool:
                    continue
                identity = (session_id, car_id, float(times[-1]))
                if identity in seen:
                    continue
                seen.add(identity)
                X.append(values)
                y.append([np.clip(gain, -6.0, 6.0) / 6.0, float(pit)])
                groups.append(track)
                metadata.append((track, session_id, car_id, float(times[-1]), float(times[-1]) + horizon))
            except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
                continue
    result = (np.asarray(X, dtype=np.float32).reshape(-1, SEQ_LEN, FEATURE_DIM),
              np.asarray(y, dtype=np.float32).reshape(-1, 2), np.asarray(groups))
    return (*result, metadata) if include_metadata else result


def split_by_track(groups):
    unique = np.unique(groups)
    if len(unique) < 2:
        raise ValueError("At least two distinct circuits are needed for independent validation")
    rng = np.random.default_rng(42)
    held_out = rng.permutation(unique)[:max(1, round(len(unique) * 0.2))]
    mask = np.isin(groups, held_out)
    return np.flatnonzero(~mask), np.flatnonzero(mask)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default="data/lstm_training/v2")
    parser.add_argument("--out", default="models/lstm/lstm_candidate_v2.pt")
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--inspect", action="store_true", help="Inspect usable data without training or PyTorch")
    args = parser.parse_args()
    X, y, groups = load_dataset(args.data_dir)
    print(f"Usable samples: {len(X)}; circuits: {len(np.unique(groups))}; pit positives: {int(y[:,1].sum())}")
    if args.inspect:
        return
    if len(X) < MIN_SAMPLES:
        parser.error(f"Need at least {MIN_SAMPLES} usable samples for an experimental run")
    try:
        train, val = split_by_track(groups)
    except ValueError as exc:
        parser.error(str(exc))
    if len(train) < 50 or len(val) < 20:
        parser.error("Need at least 50 training and 20 independent validation samples")
    if len(np.unique(y[train, 1])) < 2 or len(np.unique(y[val, 1])) < 2:
        parser.error("Both splits need pit-entry and no-entry examples")
    if args.epochs < 1 or args.batch_size < 1 or not math.isfinite(args.lr) or args.lr <= 0:
        parser.error("Invalid training parameters")
    out = Path(args.out)
    if out.name.casefold() == "lstm_model.pt":
        parser.error("Experimental candidates must not overwrite the live model")
    try:
        import torch
        import torch.nn.functional as F
        from autopilot.lstm_predictor import LSTMModel, LSTMPredictor
    except ImportError as exc:
        parser.error(f"PyTorch is required for training, but not for --inspect: {exc}")
    torch.manual_seed(42)
    device = ("cuda" if torch.cuda.is_available() else "cpu") if args.device == "auto" else args.device
    model = LSTMModel().to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr)
    rng = np.random.default_rng(42)

    def evaluate(indices, training=False):
        model.train(training)
        sums = np.zeros(2)
        for start in range(0, len(indices), args.batch_size):
            rows = indices[start:start + args.batch_size]
            xb = torch.as_tensor(X[rows], device=device)
            target = torch.as_tensor(y[rows], device=device)
            with torch.set_grad_enabled(training):
                pos, _, _, _, _, pit, _ = model(xb)
                lp = F.mse_loss(pos.squeeze(-1), target[:, 0])
                # Brier loss gives a direct comparison to a prevalence baseline.
                lb = F.mse_loss(pit.squeeze(-1), target[:, 1])
                loss = lp + lb
                if training:
                    optimizer.zero_grad()
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                    optimizer.step()
            sums += np.array([lp.item(), lb.item()]) * len(rows)
        return sums / len(indices)

    baseline = np.array([np.mean(y[val, 0] ** 2),
                         np.mean((y[val, 1] - y[train, 1].mean()) ** 2)])
    best_loss = float("inf")
    best_state = None
    best_metrics = None
    for epoch in range(args.epochs):
        tr = evaluate(rng.permutation(train), True)
        va = evaluate(val)
        logger.info(f"Epoch {epoch+1}/{args.epochs}: train={tr.tolist()} validation={va.tolist()}")
        if np.isfinite(va).all() and va.sum() < best_loss:
            best_loss = float(va.sum())
            best_metrics = va.tolist()
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    if best_state is None:
        raise RuntimeError("Training did not produce finite validation metrics")
    report = {
        "train_samples": len(train), "validation_samples": len(val),
        "train_tracks": np.unique(groups[train]).tolist(),
        "validation_tracks": np.unique(groups[val]).tolist(),
        "validation_position_mse": best_metrics[0], "validation_pit_brier": best_metrics[1],
        "baseline_position_mse": float(baseline[0]), "baseline_pit_brier": float(baseline[1]),
        "beats_both_baselines": bool(np.all(np.asarray(best_metrics) < baseline)),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(suffix=".pt", dir=out.parent)
    os.close(fd)
    try:
        torch.save({"model_state_dict": best_state, "sequence_length": SEQ_LEN,
                    "feature_names": LSTMPredictor.FEATURE_NAMES, "schema_version": 2,
                    "experimental": True, "trained_heads": ["position_change", "pit_entry"],
                    "sample_interval_seconds": 1.0, "prediction_horizon_seconds": 10.0,
                    "validation": report}, temp)
        os.replace(temp, out)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    print(json.dumps(report, indent=2))
    print(f"Experimental candidate: {out} (not approved for live use)")


if __name__ == "__main__":
    main()
