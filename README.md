# ZERO-WAIT synthetic DES v2

`SYNTHETIC_OFFLINE_NOT_CHESSCON`

This is a standalone Python 3.11 discrete-event study. It is deliberately separate from every CHESSCON project, safe copy, diagnostic, and archive. The model and analysis use the standard library; Pillow is used only to render the two exported PNG figures.

## What it models

Each replication has one STS crane, five one-container internal transfer vehicles (ITVs), one yard-service point, one physical pre-stage position, and 120 import moves. `R0_REACTIVE` selects an ITV only when the STS requests one. `R1_ZERO_WAIT` evaluates every five seconds, commits a physical reservation at the final grid tick 10 to less than 15 seconds before its nominal forecast handoff, chooses the lowest predicted-ETA eligible ITV, allows only one staged ITV, falls back to the reactive policy if staging is infeasible, and can advance to an unblocked task among the next three candidates. It forecasts a nominal 130-second STS service at move start; it cannot observe the realised future service draw or a post-selection vehicle-delay event.

The JSON manifest pre-registers distributions, scenarios, seeds, metrics, and analysis conventions. The paired random tape is deterministic and keyed by condition, seed, task, vehicle, and event label; a given R0/R1 pair therefore uses the same external random inputs even when its policy makes a different assignment choice.

## Run

From this directory:

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python run_study.py
.venv/bin/python verify_package.py
```

`run_study.py` writes a fully materialized common-random-number tape, raw per-move and per-run CSV and JSON outputs, paired summaries, two PNG figures, metadata, failure records, and `generated/SHA256_MANIFEST.csv`. Per-move traces retain reservation timing, stage/fallback state, blocked-task recovery, and the number of five-second controller evaluations performed in that cycle. It always runs all 180 planned simulations (3 conditions × 30 seeds × 2 policies) and records rather than silently discarding a failed run.

## Frontend Artifact Export

After the study and verifier pass, export the compact static bundle for the separate research viewer:

```bash
.venv/bin/python export_frontend_bundle.py --out ../zero-wait-des-viewer/public/data
```

The exporter refuses unverified or failed outputs, writes hashes and the required artifact label into every bundle file, and excludes the large raw traces and random tape from the browser payload.

## Interpretation

The primary metric is mean inter-cycle dwell over moves 2–120: the sum of each next STS-service start minus the preceding STS-service completion, divided by 119. The first, common reactive move is retained as an initial condition and excluded from the dwell denominator. The paired dwell improvement is defined as `R0 − R1`, so a positive value means lower simulated R1 dwell. The throughput difference is `R1 − R0`, so a positive value means higher simulated R1 throughput. `staged_vehicle_holding_s` is an R1-specific descriptive diagnostic, not an arm-symmetric total vehicle-wait measure. Bootstrap intervals summarize variation across paired synthetic replications only.

The registered `Triangular(12, 15, 25)` seconds is a post-demand vehicle-presentation delay. R1 may complete that same presentation primitive before the demand point. The registered `Triangular(3, 5, 8)` seconds is the common final physical handoff primitive used in both arms; it is not an R1-only faster physical transfer.

The model is intentionally uncalibrated and must be described as an offline synthetic study. It is not a substitute for future native CHESSCON setup, Project Check, controller binding, paired execution, or result export.

The pre-stage approach is represented as an abstract projected-readiness state. Road-lane conflicts, upstream queue storage, cancellation costs, and spatial conflicts outside the one physical stage position are not modelled.

## Method grounding

The study design uses distributional service/travel inputs, replication, horizontal-transport availability, crane-cycle dwell, and paired scenario comparison as DES methodology choices. The supporting methodological source is Govender, Brooks, and Bemont (2017), *The effect of multi-trailer systems on the efficiency of container movements between the ship and the stacks at the Durban Container Terminal*, South African Journal of Industrial Engineering 28(4): 80–94, https://doi.org/10.7166/28-4-1771. The advisory/operator boundary is contextualised by International Transport Forum (2021), *Container Port Automation: Impacts and Implications*, https://doi.org/10.1787/8db18610-en. Neither source calibrates or validates this model.
