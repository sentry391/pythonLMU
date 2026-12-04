"""Chronological shadow evaluation of a fresh or pretrained LSTM per race.

Replays validated recorded samples in game-clock order. A forecast is saved
at the end of its input sequence; its outcome is scored and learned only
when the future horizon has elapsed. Never issues LMU commands or installs
a live model. This is a research simulation, not a live training worker.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path

import numpy as np
from train_lstm import load_dataset


def evaluate_session(X, y, metadata, rows, learner, warmup=100):
    """Test-then-train, in game-clock order, with a new learner per session."""
    events = defaultdict(lambda: {"predict": [], "resolve": []})
    for i in rows:
        _, _, _, predicted_at, observed_at = metadata[i]
        if observed_at <= predicted_at:
            raise ValueError("Outcome must follow forecast")
        events[predicted_at]["predict"].append(i)
        events[observed_at]["resolve"].append(i)
    pending = {}
    seen = 0
    pit_total = 0.0
    errors = np.zeros(2, dtype=np.float64)
    baselines = np.zeros(2, dtype=np.float64)
    evaluated = 0
    for clock in sorted(events):
        event = events[clock]
        # At time t, matured labels are available before new forecasts.
        resolved = event["resolve"]
        if resolved:
            for i in resolved:
                forecast, baseline, prior_seen = pending.pop(i)
                if prior_seen >= warmup:
                    errors += (forecast - y[i]) ** 2
                    baselines += (baseline - y[i]) ** 2
                    evaluated += 1
            learner.learn(X[resolved], y[resolved])
            seen += len(resolved)
            pit_total += float(y[resolved, 1].sum())
        forecast_rows = event["predict"]
        if forecast_rows:
            prediction = np.asarray(learner.predict(X[forecast_rows]), dtype=np.float64)
            if prediction.shape != (len(forecast_rows), 2) or not np.isfinite(prediction).all():
                raise RuntimeError("Invalid prediction")
            prediction[:, 0] = np.clip(prediction[:, 0], -1, 1)
            prediction[:, 1] = np.clip(prediction[:, 1], 0, 1)
            baseline = np.array([0.0, (pit_total + 1.0) / (seen + 2.0)])
            for i, pred in zip(forecast_rows, prediction):
                pending[i] = (pred.copy(), baseline.copy(), seen)
    return {
        "matured_samples": seen, "evaluated_samples": evaluated,
        "warmup_samples": warmup,
        "position_mse": float(errors[0] / evaluated) if evaluated else None,
        "pit_brier": float(errors[1] / evaluated) if evaluated else None,
        "baseline_position_mse": float(baselines[0] / evaluated) if evaluated else None,
        "baseline_pit_brier": float(baselines[1] / evaluated) if evaluated else None,
    }


class OnlineLearner:
    """Bounded single-pass CPU updates; no state shared between races."""

    def __init__(self, base=None, lr=1e-4, batch_size=32, seed=42):
        import torch
        from autopilot.lstm_predictor import LSTMModel, LSTMPredictor
        self.torch = torch
        self.batch_size = batch_size
        torch.manual_seed(seed)
        self.model = LSTMModel().cpu()
        if base:
            checkpoint = torch.load(base, map_location="cpu", weights_only=True)
            if (checkpoint.get("schema_version") != 2 or checkpoint.get("experimental") is not True
                    or checkpoint.get("sequence_length") != 30
                    or checkpoint.get("feature_names") != LSTMPredictor.FEATURE_NAMES
                    or checkpoint.get("trained_heads") != ["position_change", "pit_entry"]
                    or checkpoint.get("sample_interval_seconds") != 1.0
                    or checkpoint.get("prediction_horizon_seconds") != 10.0):
                raise ValueError("Incompatible experimental base")
            self.model.load_state_dict(checkpoint["model_state_dict"])
        self.optimizer = torch.optim.Adam(self.model.parameters(), lr=lr)

    def predict(self, X):
        self.model.eval()
        chunks = []
        with self.torch.no_grad():
            for start in range(0, len(X), self.batch_size):
                pos, _, _, _, _, pit, _ = self.model(self.torch.as_tensor(X[start:start + self.batch_size]))
                chunks.append(self.torch.cat((pos, pit), dim=1).cpu().numpy())
        return np.concatenate(chunks)

    def learn(self, X, y):
        self.model.train()
        for start in range(0, len(X), self.batch_size):
            xb = self.torch.as_tensor(X[start:start + self.batch_size])
            target = self.torch.as_tensor(y[start:start + self.batch_size])
            pos, _, _, _, _, pit, _ = self.model(xb)
            loss = ((pos.squeeze(-1) - target[:, 0]) ** 2).mean() + ((pit.squeeze(-1) - target[:, 1]) ** 2).mean()
            if not self.torch.isfinite(loss):
                raise RuntimeError("Non-finite training loss")
            self.optimizer.zero_grad()
            loss.backward()
            self.torch.nn.utils.clip_grad_norm_(self.model.parameters(), 1.0)
            self.optimizer.step()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default="data/lstm_training/v2")
    parser.add_argument("--base", type=Path, help="Optional compatible experimental checkpoint")
    parser.add_argument("--warmup", type=int, default=100)
    args = parser.parse_args()
    if args.warmup < 0:
        parser.error("Warmup must be nonnegative")
    X, y, _, metadata = load_dataset(args.data_dir, include_metadata=True)
    if not metadata:
        parser.error("No validated race samples")
    grouped = defaultdict(list)
    for i, (track, session_id, _, _, _) in enumerate(metadata):
        grouped[(track, session_id)].append(i)
    if args.base:
        import torch
        checkpoint = torch.load(args.base, map_location="cpu", weights_only=True)
        report = checkpoint.get("validation", {})
        train_tracks = report.get("train_tracks")
        validation_tracks = report.get("validation_tracks")
        if not isinstance(train_tracks, list) or not train_tracks or not isinstance(validation_tracks, list) or not validation_tracks:
            parser.error("Base training and model-selection circuits must be known")
        used_tracks = {str(track).strip().casefold() for track in train_tracks + validation_tracks}
        grouped = {key: rows for key, rows in grouped.items() if key[0] not in used_tracks}
        if not grouped:
            parser.error("No races on circuits outside base training and validation")
    reports = []
    for (track, session_id), rows in grouped.items():
        learner = OnlineLearner(base=args.base)
        report = evaluate_session(X, y, metadata, rows, learner, warmup=args.warmup)
        reports.append({"track": track, "session_id": session_id, **report})
    print(json.dumps({"mode": "adapted_base" if args.base else "from_scratch",
                      "research_only": True, "sessions": reports}, indent=2))


if __name__ == "__main__":
    main()
