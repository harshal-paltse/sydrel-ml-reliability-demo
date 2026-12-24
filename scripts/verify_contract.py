"""Regression verification: a deliberate FAIL is expected only in this test."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installation-report", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    summary = {}
    for scenario, expected_exit, status in (
        ("healthy", 0, "pass"),
        ("degraded", 1, "fail"),
    ):
        result = subprocess.run(
            [
                sys.executable, "-I", "-B", str(ROOT / "scripts" / "run_gate.py"),
                "--installation-report", str(args.installation_report.resolve()),
                "--scenario", scenario, "--output-dir", str(output / scenario),
            ],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=480,
            check=False,
        )
        print(result.stdout, end="", flush=True)
        if result.stderr:
            print(result.stderr, file=sys.stderr, end="", flush=True)
        (output / f"{scenario}.log").write_text(
            result.stdout + "\n" + result.stderr, encoding="utf-8"
        )
        require(result.returncode == expected_exit, f"Unexpected {scenario} exit.")
        gate = json.loads((output / scenario / "gate-summary.json").read_text(encoding="utf-8"))
        require(gate["gate_status"] == status, f"Unexpected {scenario} gate status.")
        require(gate["eligible_for_deployment"] is (scenario == "healthy"), "Eligibility mismatch.")
        require(gate["process_exit_code"] == expected_exit, "Process exit mismatch.")
        report = json.loads(
            (output / scenario / "reliability-report.json").read_text(encoding="utf-8")
        )
        if scenario == "healthy":
            require(gate["accuracy"] >= 0.9, "Healthy model performance failed.")
            require(gate["drift_score"] == 0.0, "Healthy drift detected.")
            require(not gate["is_incident"], "Unexpected healthy incident.")
        else:
            require(gate["accuracy"] < 0.9, "Degraded model accuracy not detected.")
            require(len(gate["drifted_features"]) == 3, "Expected all features drifted.")
            require({
                "drift.max_score_fail", "drift.max_psi_fail", "performance.min_accuracy",
            }.issubset(gate["blocking_rules"]), "Expected blocking rules missing.")
            require(gate["primary_cause"] == "covariate_shift", "Unexpected primary diagnosis.")
            require(any(
                h["category"] == "upstream_data_corruption" and h["evidence"]
                for h in report["diagnosis"]["hypotheses"]
            ), "Missing secondary integrity evidence.")
            require(gate["recommended_action"] == "quarantine_batch", "Quarantine missing.")
            require(gate["requires_approval"] is True, "Approval requirement missing.")
        require(gate["remediation_executed"] is False, "Unexpected remediation execution.")
        summary[scenario] = gate
    (output / "contract-summary.json").write_text(
        json.dumps({"verification": "passed", "scenarios": summary}, indent=2) + "\n",
        encoding="utf-8",
    )
    print("CONTRACT PASSED — candidate gate returned 0 and 1 respectively.")


if __name__ == "__main__":
    main()
