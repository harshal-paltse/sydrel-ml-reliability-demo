# Sydrel consumer demo — ML reliability gating

An independent, disposable ML consumer repository demonstrating the public
[Sydrel v0.2.1 Alpha package](https://pypi.org/project/sydrel/0.2.1/).
It does not import the Sydrel source checkout or require its server,
database, dashboard, model-upload API, or credentials.

## Architecture

```text
candidate.json / manual scenario
        |
        v
Train synthetic scikit-learn model -> Reference + candidate telemetry
        |
        v
Sydrel CLI: policy-validate -> profile -> check -> JSON report
        |
        +--- PASS (0) -----> eligibility job may run (no deployment)
        |
        +--- FAIL (1) -----> eligibility blocked
        |
        +--- ERROR (2) ----> eligibility blocked
```

A separate contract job asserts both healthy and degraded outcomes. Its
successful negative test **does not** turn a failed candidate into a
successful gate. The eligibility job requires both jobs to succeed.

## Local quick start

Use Python 3.12 on Linux in a new virtual environment. Dependencies are
pinned to the versions tested for this synthetic demo. Use a fresh
installation so pip records the official wheel in its installation report.
The runner verifies the package version, import location and official
Sydrel wheel SHA256 before generating or evaluating data.

Linux/macOS:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip --isolated install --index-url https://pypi.org/simple/ --only-binary=:all: --report installation-report.json -r requirements.txt
python -m pip check

# Default candidate defined by candidate.json (healthy at review time).
python -I -B scripts/run_gate.py --installation-report installation-report.json --output-dir outputs/candidate

# Deliberately degraded candidate; the command is expected to exit 1.
python -I -B scripts/run_gate.py --installation-report installation-report.json --scenario degraded --output-dir outputs/degraded
echo "Gate exit code: $?"

# Regression verification: exits 0 only if healthy and degraded gates behave correctly.
python -I -B scripts/verify_contract.py --installation-report installation-report.json --output-dir outputs/contract
```

Windows PowerShell (not yet validated for this demo):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip --isolated install --index-url https://pypi.org/simple/ --only-binary=:all: --report installation-report.json -r requirements.txt
.\.venv\Scripts\python.exe -m pip check

.\.venv\Scripts\python.exe -I -B scripts/run_gate.py --installation-report installation-report.json --output-dir outputs/candidate

.\.venv\Scripts\python.exe -I -B scripts/run_gate.py --installation-report installation-report.json --scenario degraded --output-dir outputs/degraded
Write-Host "Gate exit code: $LASTEXITCODE"

.\.venv\Scripts\python.exe -I -B scripts/verify_contract.py --installation-report installation-report.json --output-dir outputs/contract
```

Pass a new output directory for each run. Existing outputs are not overwritten.
A local copy of the exact official wheel may also be used with pip's
installation report, provided the wheel remains available for verification.
Compiled dependencies and OS support vary; do not change application-control
or other security settings to run the demo.

## GitHub Actions verification

There are two independent workflows with distinct job/check names:

- **ML Reliability Gate** (`.github/workflows/ml-reliability-gate.yml`):
  runs on pull requests and pushes to main. The candidate gate always reads
  the checked-in `candidate.json`; it does not accept scenario overrides.
- **ML Reliability Experiment** (`.github/workflows/ml-reliability-experiment.yml`):
  runs on manual dispatch only. Open **Actions → ML Reliability Experiment**
  to select candidate, healthy or degraded without editing the configuration.
  Its checks have distinct Manual names and are not required PR checks.

| Scenario | Contract job | Candidate gate | Eligibility job |
| --- | --- | --- | --- |
| healthy | expected success | expected success | expected success |
| degraded | expected success | expected failure | expected skipped |
| invalid package/report | may fail | expected failure | expected skipped |

After the workflow hardening is merged and successful push/PR checks are
visible, configure a separately authorized ruleset or branch protection on
main with the following required GitHub Actions checks (verify the exact
emitted contexts and expected GitHub Actions app before enabling):

- `Required candidate reliability gate`
- `Required gate contract`

Do not require Manual experiment checks or rely solely on the downstream
eligibility job: skipped jobs can be accepted as successful required
checks. The actual candidate-gate result must be required. The workflow
alone does not enforce branch protection or prevent administrators from
changing repository settings. Keep the workflow, policy and gate code
reviewed and protected; require trusted review for changes affecting them.

Change `candidate.json` to degraded in a throwaway PR to test normal merge
blocking **after** protection has been configured. Do not merge the test
PR. A successful manual experiment does not prove PR eligibility.
In a real pipeline, replace the echo-only eligibility job with a separately
authorized deploy job depending on the gate. No deployment occurs here.

## Reports and gate contract

The candidate artifact (`sydrel-candidate-evidence` or
`sydrel-experiment-candidate-evidence`) includes package provenance, policy, generated
reference and candidate CSVs, reference profile, model metrics, CLI logs,
`reliability-report.json` and `gate-summary.json`. The contract artifact
(`sydrel-contract-evidence` or `sydrel-experiment-contract-evidence`)
includes separate healthy and degraded runs. Both upload steps use
`if: always()` to retain available evidence even when a gate fails.
Missing reports, invalid provenance and CLI/report inconsistencies fail
closed (exit 2). The consumer also blocks WARN (exit 1), even if Sydrel's
policy gives WARN a zero exit code; adjust only with explicit review.

These are synthetic datasets, not personal data. For actual ML telemetry,
upload only reviewed, non-sensitive artifacts and use suitable retention
and access policies; never blindly export production datasets.

## Expected controlled results

| Metric | Healthy | Degraded |
| --- | --- | --- |
| Candidate rows | 1,200 | 1,200 |
| Model accuracy | 100% | 50% |
| Model mean confidence (rounded) | 99.98% | 100% |
| Sydrel health score | 100/100 | 60/100 |
| Drift score | 0.0 | 1.0 |
| Candidate gate exit | 0 | 1 |
| Eligibility | yes | no |
| Remediation recommendation | notify_only | quarantine_batch |

The reference, training and evaluation cohorts are independently generated,
deliberately separable synthetic data. A held-out candidate is corrupted
by shifting all three numerical features while retaining labels. The model
is retrained for the demonstration only; no serialized model is uploaded,
no live traffic is affected and no remediation is executed.

For real usage, keep a versioned, approved reference profile separate from
candidate generation and supply genuine telemetry, predictions, confidence
and optional ground-truth labels. Choose thresholds based on validation
and business requirements; this demo's values are not universal. This is
an Alpha evaluation, not proof of real-world model accuracy, production
readiness, third-party adoption or autonomous remediation.
