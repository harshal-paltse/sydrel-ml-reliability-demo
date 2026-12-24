"""Run the published Sydrel CLI as a fail-closed candidate reliability gate."""

import argparse
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.parse import urlsplit
from urllib.request import url2pathname

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.2.1"
WHEEL = "sydrel-0.2.1-py3-none-any.whl"
WHEEL_SHA256 = "36dc51a12eb3df98cfe9d20cbfec32dc4a34e0e428263c79b9d708a40578d2f8"


def write_json(path, value):
    path.write_text(
        json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def read_json(path):
    def reject_constant(value):
        raise ValueError(f"Non-finite JSON constant: {value}")

    return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify_installation(path):
    """Verify official package version, virtualenv origin and pip wheel digest."""
    import sydrel

    require(sys.prefix != sys.base_prefix, "Use a dedicated virtual environment.")
    require(importlib.metadata.version("sydrel") == VERSION, "Wrong installed version.")
    require(sydrel.__version__ == VERSION, "Wrong SDK version.")
    require(
        Path(sydrel.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()),
        "Sydrel was not imported from this virtual environment.",
    )
    entries = [
        item for item in read_json(path)["install"]
        if item["metadata"]["name"].lower() == "sydrel"
    ]
    require(len(entries) == 1, "Fresh Sydrel installation report required.")
    entry = entries[0]
    require(entry["metadata"]["version"] == VERSION, "Wrong reported version.")
    require(not entry.get("is_yanked", False), "Yanked package.")
    download = entry["download_info"]
    digest = download["archive_info"]["hashes"]["sha256"].lower()
    require(digest == WHEEL_SHA256, "Official Sydrel wheel SHA256 mismatch.")
    source = urlsplit(download["url"])
    if source.scheme == "file":
        wheel = Path(url2pathname(source.path))
        require(wheel.name == WHEEL, "Unexpected local wheel.")
        require(hashlib.sha256(wheel.read_bytes()).hexdigest() == digest, "Local wheel changed.")
        method = "verified_offline_wheel"
    else:
        require(
            source.scheme == "https" and source.hostname == "files.pythonhosted.org"
            and source.path.rsplit("/", 1)[-1] == WHEEL,
            "Unexpected public distribution URL.",
        )
        method = "official_pypi_file_host"
    return {
        "package": "sydrel",
        "version": VERSION,
        "wheel": WHEEL,
        "sha256": digest,
        "installation_method": method,
        "python": sys.version.split()[0],
        "scikit_learn": importlib.metadata.version("scikit-learn"),
    }


def run_logged(output, name, command):
    result = subprocess.run(
        command,
        cwd=output,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )
    (output / f"{name}.log").write_text(
        result.stdout + "\n" + result.stderr, encoding="utf-8"
    )
    print(f"{name}: exit {result.returncode}", flush=True)
    return result.returncode


def evaluate_report(payload, actual_exit, metrics):
    """Return a strict deployment decision, never convert CLI failure to success."""
    gate = payload["gate"]
    status = gate["status"]
    require(status in {"pass", "warn", "fail"}, f"Unknown gate status: {status}")
    require(type(gate["exit_code"]) is int, "Invalid report exit code.")
    require(type(gate["passed"]) is bool, "Invalid report pass flag.")
    require(gate["exit_code"] == actual_exit, "CLI/report exit code mismatch.")
    require(actual_exit in (0, 1), "Unexpected CLI exit code.")
    if status == "pass":
        require(gate["passed"] and actual_exit == 0, "Inconsistent PASS.")
    if status == "fail":
        require(not gate["passed"] and actual_exit == 1, "Inconsistent FAIL.")

    report = payload["report"]
    accuracy = report["performance"]["metrics"]["accuracy"]
    confidence = report["performance"]["confidence_metrics"]["avg_confidence"]
    require(
        math.isclose(accuracy, metrics["accuracy"], abs_tol=0.001),
        "Sydrel/model accuracy mismatch.",
    )
    require(
        math.isclose(confidence, metrics["average_confidence"], abs_tol=0.001),
        "Sydrel/model confidence mismatch.",
    )
    diagnosis = payload["diagnosis"]
    plan = payload["remediation_plan"]
    eligible = status == "pass" and actual_exit == 0 and gate["passed"]
    return {
        "scenario": metrics["scenario"],
        "eligible_for_deployment": eligible,
        "gate_status": status,
        "cli_exit_code": actual_exit,
        "process_exit_code": 0 if eligible else 1,
        "health_score": report["health_score"],
        "accuracy": accuracy,
        "average_confidence": confidence,
        "drift_score": report["drift"]["drift_score"],
        "drifted_features": report["drift"]["drifted_features"],
        "blocking_rules": [
            rule["rule_id"] for rule in gate["evaluations"]
            if not rule["passed"] and rule["action"] == "fail"
        ],
        "is_incident": diagnosis["is_incident"],
        "primary_cause": (diagnosis.get("primary_cause") or {}).get("category"),
        "recommended_action": plan["recommended_action"],
        "requires_approval": plan["requires_approval"],
        "remediation_executed": False,
        "synthetic_data": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installation-report", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--scenario", choices=("candidate", "healthy", "degraded"), default="candidate"
    )
    args = parser.parse_args()
    output = args.output_dir.resolve()
    # Refuse to overwrite an existing run, even when that run failed.
    output.mkdir(parents=True, exist_ok=False)
    scenario = args.scenario

    try:
        if scenario == "candidate":
            config = read_json(ROOT / "candidate.json")
            require(set(config) == {"scenario"}, "Invalid candidate configuration.")
            scenario = config["scenario"]
        require(scenario in ("healthy", "degraded"), "Invalid candidate scenario.")
        write_json(output / "package-provenance.json", verify_installation(
            args.installation_report.resolve()
        ))
        shutil.copyfile(ROOT / "policy" / "sydrel.yaml", output / "sydrel.yaml")
        python = [sys.executable, "-I", "-B"]
        cli = [*python, "-m", "sydrel.cli"]

        steps = [
            ("prepare", [
                *python, str(ROOT / "scripts" / "prepare_candidate.py"),
                "--scenario", scenario, "--output-dir", str(output),
            ]),
            ("sydrel-version", [*cli, "version"]),
            ("policy-validation", [*cli, "policy-validate", "sydrel.yaml"]),
            ("reference-profile", [
                *cli, "profile", "reference.csv",
                "--model-name", "synthetic-customer-churn",
                "--model-version", "v1",
                "--out", "reference_profile.json",
            ]),
        ]
        for name, command in steps:
            require(run_logged(output, name, command) == 0, f"{name} failed.")

        # Deliberately no continue-on-error; preserve the candidate's gate outcome.
        rc = run_logged(output, "sydrel-check", [
            *cli, "check", "candidate.csv",
            "--reference", "reference_profile.json",
            "--policy", "sydrel.yaml",
            "--pred-col", "prediction",
            "--target-col", "actual",
            "--conf-col", "confidence",
            "--format", "json",
            "--out-file", "reliability-report.json",
        ])
        payload = read_json(output / "reliability-report.json")
        summary = evaluate_report(payload, rc, read_json(output / "model-metrics.json"))
        write_json(output / "gate-summary.json", summary)
        print(json.dumps(summary, indent=2), flush=True)
        return summary["process_exit_code"]

    except Exception as error:
        # Missing or inconsistent reports are infrastructure failures, not a PASS.
        summary = {
            "scenario": scenario,
            "eligible_for_deployment": False,
            "gate_status": "error",
            "process_exit_code": 2,
            "error": f"{type(error).__name__}: {error}",
            "remediation_executed": False,
        }
        write_json(output / "gate-summary.json", summary)
        print(json.dumps(summary, indent=2), file=sys.stderr, flush=True)
        return 2


if __name__ == "__main__":
    sys.exit(main())
