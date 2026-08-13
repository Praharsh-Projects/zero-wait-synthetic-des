# Phase 02: Frontend Export Bridge

## Commands

```bash
.venv/bin/python -m unittest discover -s tests -p 'test_export_bundle.py' -v
.venv/bin/python verify_package.py
.venv/bin/python export_frontend_bundle.py --out <temporary-output>
```

## Result

- Exporter output is deterministic across two independent writes.
- `summary.json` is 9.6 KB; `runs.json` is 19 KB.
- Default and selected trace files are approximately 112–113 KB each, inside the 250 KB lazy-load budget.
- The selected disruption trace is seed 5 because it has the highest recorded blocked-task recovery count.
- Every emitted JSON payload carries `SYNTHETIC_OFFLINE_NOT_CHESSCON`, source hashes, and a deterministic study-date timestamp.
- Raw per-move records and the materialized random tape are excluded from the browser payload.

## Reproducibility Corrections

- Pillow is required for PNG figure rendering and is declared in `requirements.txt`.
- The manifest and claim scanners now ignore Git metadata and local environments. This fixes tooling behavior only; no model, random tape, scenario, or registered metric was modified.
- Trace seconds are compacted to two decimal places. The exported trace's recomputed dwell is therefore checked to display precision; paired summary values retain six decimals from the source study.
