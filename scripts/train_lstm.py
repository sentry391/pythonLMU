"""Offline LSTM trainer for the LMU broadcast autopilot.

Consumes the training batches written by autopilot.lstm_data_collector
(``data/lstm_training/training_batch_*.json``), each sample holding a 30-step
sequence of the same 32-dim normalized feature vectors that live inference
uses (autopilot.lstm_predictor.extract_features) plus an outcome dict, and
produces ``models/lstm/lstm_model.pt`` in the exact schema that
LSTMPredictor.load_model() reads.

Usage:
    py -3.12 scripts/train_lstm.py [--epochs 10] [--lr 0.001] [--out models/lstm/lstm_model.pt]
"""
import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import numpy as np
from loguru import logger

from autopilot.lstm_predictor import LSTMModel, LSTMPredictor

try:
    import torch
    import torch.nn.functional as F
    TORCH_OK = True
except Exception as exc:  # pragma: no cover
    TORCH_OK = False
    torch = None
    F = None
    logger.error(f"PyTorch not available: {exc}")


SEQ_LEN = 30
FEATURE_DIM = 32
INCIDENT_CLASSES = ["accident", "spin", "off_track", "contact", "penalty"]


def _targets_from_outcome(outcome: dict):
    """Map an outcome dict to the six supervised heads."""
    position_change = float(outcome.get("position_change", 0) or 0)
    y_pos = np.clip(position_change, -6.0, 6.0) / 6.0

    y_overtake = 1.0 if bool(outcome.get("overtake_occurred", False)) else 0.0

    incident_type = outcome.get("incident_type", "") or ""
    if incident_type and incident_type in INCIDENT_CLASSES:
        y_incident = [0.2] * 5
        y_incident[INCIDENT_CLASSES.index(incident_type)] = 1.0
    else:
        # Unknown/no incident: uniform distribution maximises entropy of the
        # softmax head, i.e. "never be confident about an incident".
        y_incident = [0.2] * 5

    lap_time_change = float(outcome.get("lap_time_change", 0) or 0)
    y_pace = np.clip(lap_time_change, -0.5, 0.5)

    y_battle = np.clip(float(outcome.get("battle_trend", 0) or 0), -1.0, 1.0)

    y_pit = 1.0 if bool(outcome.get("pitted", False) or outcome.get("pit_occurred", False)) else 0.0

    return (
        np.float32(y_pos),
        np.float32(y_overtake),
        np.array(y_incident, dtype=np.float32),
        np.float32(y_pace),
        np.float32(y_battle),
        np.float32(y_pit),
    )


def load_dataset(data_dir: str, seq_len: int):
    """Load all batch files into (X, targets)."""
    paths = sorted(glob.glob(os.path.join(data_dir, "*.json")))
    if not paths:
        return None, None

    X_list = []
    y_pos, y_overtake, y_inc, y_pace, y_battle, y_pit = [], [], [], [], [], []

    skipped = 0
    for path in paths:
        try:
            with open(path, "r", encoding="utf-8") as fh:
                samples = json.load(fh)
        except Exception as exc:
            logger.warning(f"Skipping unreadable batch {path}: {exc}")
            continue

        for sample in samples:
            sequence = sample.get("sequence") or []
            if len(sequence) < seq_len:
                skipped += 1
                continue
            seq = sequence[-seq_len:]
            vectors = []
            valid = True
            for frame in seq:
                vec = frame.get("feature_vector")
                if vec is None:
                    # Older batches without the normalized vector cannot be
                    # rebuilt faithfully (car_class positions need all_cars).
                    valid = False
                    break
                arr = np.asarray(vec, dtype=np.float32)
                if arr.size != FEATURE_DIM:
                    valid = False
                    break
                vectors.append(arr)
            if not valid:
                skipped += 1
                continue

            targets = _targets_from_outcome(sample.get("outcome") or {})
            X_list.append(np.stack(vectors, axis=0))
            y_pos.append(targets[0]); y_overtake.append(targets[1])
            y_inc.append(targets[2]); y_pace.append(targets[3])
            y_battle.append(targets[4]); y_pit.append(targets[5])

    if skipped:
        logger.warning(f"Skipped {skipped} samples (short sequence or no feature_vector)")

    if not X_list:
        return None, None

    X = np.stack(X_list, axis=0)
    targets = (
        np.asarray(y_pos, dtype=np.float32),
        np.asarray(y_overtake, dtype=np.float32),
        np.asarray(y_inc, dtype=np.float32),
        np.asarray(y_pace, dtype=np.float32),
        np.asarray(y_battle, dtype=np.float32),
        np.asarray(y_pit, dtype=np.float32),
    )
    return X, targets


def main():
    parser = argparse.ArgumentParser(description="Train the LSTM autopilot predictor")
    parser.add_argument("--data-dir", default="data/lstm_training")
    parser.add_argument("--out", default="models/lstm/lstm_model.pt")
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--seq-len", type=int, default=SEQ_LEN)
    parser.add_argument("--device", default="auto")
    args = parser.parse_args()

    if not TORCH_OK:
        sys.exit(1)

    device = args.device
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"

    X, targets = load_dataset(args.data_dir, args.seq_len)
    if X is None:
        logger.error(
            f"No usable training samples found in {args.data_dir}. "
            "Run the autopilot with LSTM enabled so the data collector "
            "writes feature vectors first."
        )
        sys.exit(1)

    n = len(X)
    logger.info(f"Loaded {n} samples, X={X.shape}, device={device}")

    # Deterministic 85/15 train/val split
    rng = np.random.RandomState(0)
    idx = rng.permutation(n)
    n_val = max(1, int(n * 0.15))
    val_idx, train_idx = idx[:n_val], idx[n_val:]

    def make_target(rows, k):
        vals = [targets[k][r] for r in rows]
        arr = np.stack(vals, axis=0).astype(np.float32)
        return torch.FloatTensor(arr).to(device)

    Xv = torch.stack([torch.FloatTensor(X[r]) for r in val_idx]).to(device)
    val_t = [make_target(val_idx, k) for k in range(6)]

    model = LSTMModel().to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr)

    def loss_batch(xb, tb):
        pos, overtake, incident, pace, battle, pit, _hidden = model(xb)
        l_pos = F.mse_loss(pos.squeeze(-1), tb[0])
        l_overtake = F.mse_loss(overtake.squeeze(-1), tb[1])
        l_incident = -torch.mean(torch.sum(tb[2] * torch.log(incident + 1e-7), dim=1))
        l_pace = F.mse_loss(pace.squeeze(-1), tb[3])
        l_battle = F.mse_loss(battle.squeeze(-1), tb[4])
        l_pit = F.mse_loss(pit.squeeze(-1), tb[5])
        return l_pos + l_overtake + l_incident + l_pace + l_battle + l_pit

    batch_size = args.batch_size
    n_train = len(train_idx)
    for epoch in range(1, args.epochs + 1):
        model.train()
        order = rng.permutation(n_train)
        total = 0.0
        for start in range(0, n_train, batch_size):
            rows = [train_idx[i] for i in order[start:start + batch_size]]
            xb = torch.stack([torch.FloatTensor(X[r]) for r in rows]).to(device)
            tb = [make_target(rows, k) for k in range(6)]
            optimizer.zero_grad()
            loss = loss_batch(xb, tb)
            loss.backward()
            optimizer.step()
            total += loss.item() * len(rows)

        model.eval()
        with torch.no_grad():
            pos, overtake, incident, pace, battle, pit, _hidden = model(Xv)
            v_pos = F.mse_loss(pos.squeeze(-1), val_t[0]).item()
            v_overtake = F.mse_loss(overtake.squeeze(-1), val_t[1]).item()
            v_pace = F.mse_loss(pace.squeeze(-1), val_t[3]).item()
            v_battle = F.mse_loss(battle.squeeze(-1), val_t[4]).item()
            v_pit = F.mse_loss(pit.squeeze(-1), val_t[5]).item()
            v_loss = v_pos + v_overtake + v_pace + v_battle + v_pit

        logger.info(
            f"epoch {epoch}/{args.epochs} train_loss={total / max(n_train, 1):.4f} "
            f"val_aux={v_loss:.4f} (overtake={v_overtake:.4f}, pit={v_pit:.4f})"
        )

    out = args.out
    os.makedirs(os.path.dirname(out) if os.path.dirname(out) else ".", exist_ok=True)
    torch.save({
        "model_state_dict": model.state_dict(),
        "sequence_length": args.seq_len,
        "feature_names": LSTMPredictor.FEATURE_NAMES,
    }, out)
    logger.info(f"Model saved to {out}")
    print("TRAIN_OK")


if __name__ == "__main__":
    main()