"""Train a disposable synthetic churn model and emit candidate telemetry."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

FEATURES = ["monthly_sessions", "support_requests", "tenure_months"]


def cohort(rows_per_class, seed):
    """Generate independent, deliberately separable synthetic cohorts."""
    rng = np.random.default_rng(seed)
    bounds = {
        0: [(40, 60), (0, 3), (24, 48)],
        1: [(4, 12), (8, 18), (2, 12)],
    }
    pieces = []
    for label, ranges in bounds.items():
        values = {
            feature: rng.permutation(np.linspace(*interval, rows_per_class).round(4))
            for feature, interval in zip(FEATURES, ranges, strict=True)
        }
        values["actual"] = np.full(rows_per_class, label, dtype=int)
        pieces.append(pd.DataFrame(values))
    data = pd.concat(pieces, ignore_index=True)
    return data.iloc[rng.permutation(len(data))].reset_index(drop=True)


def prepare(scenario, output):
    training = cohort(1200, 101)
    reference = cohort(600, 202)
    evaluation = cohort(600, 303)
    model = make_pipeline(
        StandardScaler(),
        LogisticRegression(C=10.0, max_iter=1000, random_state=42),
    )
    model.fit(training[FEATURES], training["actual"])
    current = evaluation[FEATURES].copy()
    if scenario == "degraded":
        current["monthly_sessions"] += 100
        current["support_requests"] -= 30
        current["tenure_months"] += 100
    predictions = model.predict(current)
    confidence = model.predict_proba(current).max(axis=1)
    if not np.isfinite(confidence).all() or not ((0 <= confidence) & (confidence <= 1)).all():
        raise RuntimeError("Invalid model confidence.")
    current["prediction"] = predictions
    current["actual"] = evaluation["actual"].to_numpy()
    current["confidence"] = confidence

    reference[FEATURES].to_csv(output / "reference.csv", index=False)
    current.to_csv(output / "candidate.csv", index=False)
    metrics = {
        "scenario": scenario,
        "training_rows": len(training),
        "reference_rows": len(reference),
        "candidate_rows": len(current),
        "accuracy": float(accuracy_score(current["actual"], predictions)),
        "average_confidence": float(confidence.mean()),
        "synthetic_data": True,
    }
    (output / "model-metrics.json").write_text(
        json.dumps(metrics, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(metrics, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", required=True, choices=("healthy", "degraded"))
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve(strict=True)
    for name in ("reference.csv", "candidate.csv", "model-metrics.json"):
        if (output / name).exists():
            raise FileExistsError(output / name)
    prepare(args.scenario, output)


if __name__ == "__main__":
    main()
