"""Train separate experimental Practice and Qualifying LSTM candidates.

No live model is created or activated. Unknown grid labels are masked,
not converted to negatives. Validation holds out entire circuits.
"""
import argparse
import json
import math
import os
from pathlib import Path
import tempfile

import numpy as np
from train_lstm import split_by_track

FEATURE_DIM = 38
SEQ_LEN = 30
HEADS = {
    "practice": ("personal_best", "first_time", "class_best"),
    "qualifying": ("personal_best", "first_time", "class_best", "grid_gain"),
}


def load_timed_dataset(directory, mode):
    heads = HEADS[mode]
    X, y, masks, groups, meta = [], [], [], [], []
    seen = set()
    for path in sorted(Path(directory).glob("training_batch_*.json")):
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(rows, list):
                continue
        except (OSError, ValueError):
            continue
        for row in rows:
            try:
                if row["schema_version"] != "timed_v1" or row["mode"] != mode:
                    continue
                track = row["track"].strip().casefold()
                session_id, car_id = row["session_id"], row["car_id"]
                if not track or not isinstance(session_id, str) or not session_id or not isinstance(car_id, str) or not car_id:
                    continue
                seq = row["sequence"]
                values = np.asarray([f["feature_vector"] for f in seq], dtype=np.float32)
                clocks = np.asarray([f["game_time"] for f in seq], dtype=np.float64)
                if values.shape != (SEQ_LEN, FEATURE_DIM) or clocks.shape != (SEQ_LEN,):
                    continue
                if not np.isfinite(values).all() or not np.isfinite(clocks).all():
                    continue
                if not np.all((np.diff(clocks) >= 0.8) & (np.diff(clocks) <= 1.5)) or not 27 <= clocks[-1] - clocks[0] <= 35:
                    continue
                outcome = row["outcome"]
                horizon = float(outcome["horizon_seconds"])
                if not 10 <= horizon <= 12:
                    continue
                if any(type(outcome.get(h)) is not bool for h in heads[:3]):
                    continue
                if outcome["personal_best"] and outcome["first_time"]:
                    continue
                if outcome["class_best"] and not (outcome["personal_best"] or outcome["first_time"]):
                    continue
                targets = [float(outcome[h]) for h in heads[:3]]
                mask = [True] * 3
                if mode == "qualifying":
                    gain = outcome.get("grid_gain")
                    if gain is not None and (type(gain) is not int or gain < 0):
                        continue
                    targets.append(float(gain > 0) if gain is not None else 0.0)
                    mask.append(gain is not None)
                identity = (session_id, car_id, float(clocks[-1]))
                if identity in seen:
                    continue
                seen.add(identity)
                X.append(values)
                y.append(targets)
                masks.append(mask)
                groups.append(track)
                meta.append((track, session_id, car_id, float(clocks[-1]), float(clocks[-1]) + horizon))
            except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
                continue
    return (np.asarray(X, dtype=np.float32).reshape(-1, SEQ_LEN, FEATURE_DIM),
            np.asarray(y, dtype=np.float32).reshape(-1, len(heads)),
            np.asarray(masks, dtype=bool).reshape(-1, len(heads)), np.asarray(groups), meta)


def supported_heads(y, masks, train, val):
    """Require both event and non-event labels in each independent split."""
    return [i for i in range(y.shape[1])
            if all(len(np.unique(y[rows, i][masks[rows, i]])) == 2 for rows in (train, val))]


def build_model(mode):
    import torch
    from torch import nn

    class TimedLSTM(nn.Module):
        def __init__(self):
            super().__init__()
            self.encoder = nn.LSTM(FEATURE_DIM, 32, batch_first=True)
            self.head = nn.Linear(32, len(HEADS[mode]))

        def forward(self, x):
            sequence, _ = self.encoder(x)
            return self.head(sequence[:, -1])

    return TimedLSTM()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=tuple(HEADS))
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    mode = args.mode
    heads = HEADS[mode]
    directory = args.data_dir or Path("data/lstm_training/timed_v1") / mode
    X, y, mask, groups, _ = load_timed_dataset(directory, mode)
    print(json.dumps({"mode": mode, "samples": len(X), "circuits": len(np.unique(groups)),
                      "labels": {h: {"known": int(mask[:, i].sum()), "positive": int(y[:, i][mask[:, i]].sum())}
                                 for i, h in enumerate(heads)}}, indent=2))
    if args.inspect:
        return
    if len(X) < 100:
        parser.error("Need at least 100 valid samples for an experimental run")
    try:
        train, val = split_by_track(groups)
    except ValueError as exc:
        parser.error(str(exc))
    if len(train) < 50 or len(val) < 20:
        parser.error("Need at least 50 training and 20 independent validation samples")
    active = supported_heads(y, mask, train, val)
    if not active:
        parser.error("No target has both positive and negative examples in both splits")
    if args.epochs < 1 or args.batch_size < 1 or not math.isfinite(args.lr) or args.lr <= 0:
        parser.error("Invalid training parameters")
    out = args.out or Path("models/lstm") / f"lstm_candidate_{mode}.pt"
    if out.name.casefold() in ("lstm_model.pt", "lstm_candidate_v2.pt"):
        parser.error("Timed candidates cannot overwrite the race or live model")
    try:
        import torch
        import torch.nn.functional as F
    except ImportError as exc:
        parser.error(f"PyTorch required for training, not inspection: {exc}")
    torch.manual_seed(42)
    model = build_model(mode).cpu()
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr)
    rng = np.random.default_rng(42)
    active_mask = np.zeros(len(heads), dtype=bool)
    active_mask[active] = True
    mask = mask & active_mask

    def run(rows, training):
        model.train(training)
        errors = np.zeros(len(heads))
        counts = np.zeros(len(heads))
        for start in range(0, len(rows), args.batch_size):
            ix = rows[start:start + args.batch_size]
            known = torch.as_tensor(mask[ix])
            if not known.any():
                continue
            targets = torch.as_tensor(y[ix])
            with torch.set_grad_enabled(training):
                logits = model(torch.as_tensor(X[ix]))
                losses = F.binary_cross_entropy_with_logits(logits, targets, reduction="none")
                if training:
                    loss = losses[known].mean()
                    if not torch.isfinite(loss):
                        raise RuntimeError("Non-finite training loss")
                    optimizer.zero_grad()
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                    optimizer.step()
                square = (torch.sigmoid(logits).detach() - targets).square()
                errors += torch.where(known, square, 0).sum(0).numpy()
                counts += known.sum(0).numpy()
        return np.divide(errors, counts, out=np.zeros_like(errors), where=counts > 0)

    baseline = {}
    for i in active:
        prevalence = y[train, i][mask[train, i]].mean()
        baseline[heads[i]] = float(np.mean((y[val, i][mask[val, i]] - prevalence)**2))
    best_loss, best_state, best_metrics = float("inf"), None, None
    for epoch in range(args.epochs):
        run(rng.permutation(train), True)
        metrics = run(val, False)
        score = float(metrics[active].mean())
        print(f"Epoch {epoch+1}/{args.epochs}: validation Brier={score:.6f}")
        if math.isfinite(score) and score < best_loss:
            best_loss = score
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
            best_metrics = {heads[i]: float(metrics[i]) for i in active}
    if best_state is None:
        raise RuntimeError("No finite candidate")
    report = {"train_tracks": np.unique(groups[train]).tolist(),
              "validation_tracks": np.unique(groups[val]).tolist(),
              "train_samples": len(train), "validation_samples": len(val),
              "brier": best_metrics, "baseline_brier": baseline,
              "beats_baseline": {h: best_metrics[h] < baseline[h] for h in best_metrics}}
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(suffix=".pt", dir=out.parent)
    os.close(fd)
    try:
        torch.save({"model_state_dict": best_state, "schema_version": "timed_v1",
                    "experimental": True, "mode": mode, "feature_dim": FEATURE_DIM,
                    "sequence_length": SEQ_LEN, "heads": list(heads),
                    "trained_heads": [heads[i] for i in active],
                    "grid_gain_target": "probability_of_positive_gain",
                    "outcome_horizon_seconds": [10, 12], "validation": report}, temp)
        os.replace(temp, out)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    print(json.dumps(report, indent=2))
    print(f"Experimental candidate: {out} (not approved for live use)")


if __name__ == "__main__":
    main()
