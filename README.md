# Invoice Evidence Desk — three-way-match investigation workbench

**An AI-assisted independent public technical demo, using fictional data only.** No client data, payment initiation, fraud determination, compliance certification or production authorization.

A debit of the right value can still belong to the wrong vendor, repeat an earlier invoice, or exceed received goods. This local-first workbench separates *exception triage* from *investigation disposition*. It uses immutable fictional purchase orders, aggregate receipt snapshots, and invoice lines, with an interactive FastAPI/SQLite evidence queue and append-only-by-application decision history.

## Run locally

Python 3.12 recommended. Install the dependencies in a virtual environment (dependencies may require a package download on first setup); no remote API keys or network inference required.

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:8000. Select a queue row, compare order, receipt and invoice evidence, and save a documented disposition. Try selecting **duplicate reference** and reviewing a case; change tolerance in the evaluation panel, which intentionally does not change the fixed default queue. Reviewer states persist in local SQLite (use INVOICE_DB to set a separate database). On reload, a stale case version is rejected rather than overwriting another decision. A resolved case cannot be reopened in this demo.

```bash
python -m unittest -v test_invoice
node --check ui.js
```

## Architecture and rule design

```text
seeded PO / cumulative receipt snapshot / invoices
           |   sort invoice by day + stable ID
           v
match engine (integer quantity, cents, basis points)
           |  reasons / evidence, no label access
           v
FastAPI JSON <----> SQLite reviewer state + journal
           |
           v
browser queue / evidence detail / disposition / sensitivity analysis
```

- Identify normalized supplier/reference collisions; surface the earlier invoice ID, not a fraud verdict. Supplier is part of the duplicate key so unrelated vendors do not collide.
- Check PO existence, supplier, unit-price tolerance, cumulative reserved quantity versus ordered and received quantity separately. The clean reservation balance is calculated chronologically and only clean invoices consume it; flagged invoices remain unreserved for human review. The receipt snapshot is the assumed available quantity across the synthetic fixture, not event-timed receipt transactions.
- Use exact integer cents and compare differences in basis points. The default tolerance is 100 bps; the API benchmark exposes 0–500 bps.
- Keep multiple simultaneous reason codes, rank identity/duplicate/missing-PO exceptions first, then face value. Face value is investigation exposure, not estimated loss. Splits should not be compared against full-PO total.
- Reviewer decisions use transactional optimistic versions and notes, and record a timestamped local event. Resolving a case is an evidence disposition only; it does not change the rules, reserve additional quantity, or release funds.

## Reproducible synthetic evaluation

Seed 2712; 450 fictional purchase orders / 543 invoice rows; 100 injected positive labels across duplicate, supplier mismatch, price variance, receipt shortfall, overorder and missing-PO scenarios. Legitimate splits and clean cases are included. Labels are used only in the benchmark, not the engine or queue.

| Method | TP | FP | TN | FN | Precision | Recall |
|---|---:|---:|---:|---:|---:|---:|
| Three-way rule match | 99 | 0 | 443 | 1 | 100% | 99% |
| Invoice total vs full PO baseline | 47 | 166 | 277 | 53 | 22.07% | 47% |

99 cases flagged, aggregate face value $670,240.33 (not losses), including overlapping reason counts. The high score is expected: the fixture uses explicit rule-shaped injections with no vendor aliasing, posting latency or real-world noise. This demonstrates how an amount-only comparator misses identity exceptions and flags legitimate splits; it does not estimate performance of actual controls or establish fraud. Under the 1% tolerance, one injected price variance is intentionally missed. Results in benchmark_results.json; regenerate with:

```python
from engine import fixture, benchmark
import json
print(json.dumps(benchmark(*fixture()), indent=2))
```

No model is trained or statistically calibrated; threshold sensitivity is descriptive. A production evaluation would independently define exceptions using adjudicated evidence, account for delayed receipts/returns, hold out vendors and time periods, test tolerances and reviewer workloads, and compare with existing payable controls. Consider taxes, multi-currency, line-level receipt events and corrections, units of measure, invoice credits, partial approval and disputed balances. No authentication, segregation of duties, immutable audit storage, tenant separation, reconciliation to real ERP or encryption is implemented. Bind to localhost only; the notes are not suitable for actual personal or client data.

## API examples

- `GET /api/summary` fixed-rule benchmark and review counts.
- `GET /api/queue?reason=DUPLICATE_REFERENCE&limit=12` filtered pages.
- `GET /api/cases/{case_id}` evidence and decision history.
- `POST /api/cases/{case_id}/decision` with JSON `{"version":0,"status":"Needs evidence","note":"Request verified receipt record"}`; stale versions return 409.
- `GET /api/evaluation?tolerance_bps=250` counterfactual evaluation.

**Verification**: 17 passing unit/API/integration tests (split reservations, duplicate normalization, identity/quantity/price checks, persistence, stale updates, closure, filtering and input validation), plus Node syntax check. No source code, assets or data from an employer or client; generated HTML/CSS/JS and source use synthetic data. No bundled third-party library or model weights; dependencies are installed separately under their own terms. No license grant is included in this public demo; consult the repository owner for reuse permissions.

Interactive cloud-browser preview was not independently verified: browser returned a bearer-token error at localhost. API/static asset serving and JavaScript syntax checks passed; no claim of visual/browser interaction testing.
