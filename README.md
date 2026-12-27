# Sydrel consumer demo — ML reliability gating

A separate, founder-maintained ML consumer repository demonstrating the public
[Sydrel v0.2.2 Alpha package](https://pypi.org/project/sydrel/0.2.2/).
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

Windows PowerShell (validated with Sydrel v0.2.2 on Windows):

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

### Active main-branch enforcement

This demo repository has an [active branch ruleset](https://github.com/harshal-paltse/sydrel-ml-reliability-demo/rules/30425659)
for `main`, with pull requests and up-to-date branches required, force
pushes and branch deletion restricted, and no configured bypass actors.
The two mandatory GitHub Actions check contexts are:

- `Required candidate reliability gate`
- `Required gate contract`

The ruleset uses zero required reviewer approvals for this solo-maintainer
demonstration. Real teams should require trusted review of workflow, policy
and gate-code changes and choose suitable access and approval controls.
Manual experiments and the downstream eligibility job are not mandatory
checks. Skipped jobs may satisfy a required status check; require the
actual candidate-gate result rather than the eligibility job alone.

### Verified blocked candidate demonstration

On December 24, 2026, [test PR #2](https://github.com/harshal-paltse/sydrel-ml-reliability-demo/pull/2)
changed only `candidate.json` from `healthy` to `degraded`. The actual
required gate and a passing manual healthy experiment ran against the same
PR head commit: `5c9c24f6a4e77027ead5e0d8c4f0eb76089fbd0e`.

| Verified check | Required degraded run | Manual healthy experiment |
| --- | --- | --- |
| Gate contract | success | success |
| Candidate reliability gate | failure | success |
| Eligibility (no deployment) | skipped | success |
| PR merge state | BLOCKED | remained BLOCKED |

- [Required reliability workflow run](https://github.com/harshal-paltse/sydrel-ml-reliability-demo/actions/runs/51593074921)
- [Healthy manual experiment on the same commit](https://github.com/harshal-paltse/sydrel-ml-reliability-demo/actions/runs/51640600324)
- [Ruleset used to enforce required checks](https://github.com/harshal-paltse/sydrel-ml-reliability-demo/rules/30425659)

Both runs verified the official v0.2.1 wheel provenance. The required
candidate check failed during reliability evaluation, with exit code 1,
three drifted features, and a quarantine recommendation; it did not fail
because of a dependency or setup error. The successful manual experiment
preserved the original required check IDs and results. GitHub reported
`mergeStateStatus: BLOCKED` both before and after the experiment, while
`mergeable: MERGEABLE` indicated no merge conflict. No merge was attempted;
protected main and the ruleset remained unchanged.

### Reproduce in your own repository

Use the required gate workflow as the starting point for integration. After
successful push/PR checks are visible, separately configure main-branch
protection or a ruleset using the exact required check contexts above and
the expected GitHub Actions app. Test a deliberate degraded candidate in a
throwaway pull request, verify the actual failed check and blocked merge
state, and **do not merge** the degraded test. A successful manual
experiment is not proof that the actual candidate is eligible.

This is a scoped enforcement demonstration, not protection against actors
who can change repository settings or modify unreviewed gate logic. In a
real pipeline, replace the echo-only eligibility job with a separately
authorized deployment job depending on the gate. No deployment occurs here.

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

## Controlled demonstration results

The historical gate outcomes and metrics below were verified with Sydrel v0.2.1 in the public degraded
required run and healthy manual experiment. Candidate row count is fixed
by the synthetic fixtures.

| Metric | Healthy | Degraded |
| --- | --- | --- |
| Candidate rows (fixture size) | 1,200 | 1,200 |
| Model accuracy | 100% | 50% |
| Model mean confidence (rounded) | 99.98% | 100% |
| Sydrel health score | 100/100 | 60/100 |
| Drift score | 0.0 | 1.0 |
| Drifted features | 0 | 3 |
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
