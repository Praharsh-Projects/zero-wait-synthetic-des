# Phase 01: Source Reconnaissance

- Archive inspected: `ZERO_WAIT_SYNTHETIC_DES_PYTHON_DATA.zip`
- Archive SHA-256: `387e8fb16b40e60ee1b4e3cafe003ee85048913b7f3bf74e717ef0505bd15d47`
- Python runtime: 3.11.13
- Required package: Pillow 11.3.0 for figure generation only
- Study checks after clean regeneration: 180 completed runs, 21,600 moves, 54,000 random-tape rows, zero failed records, zero claim-scan violations.
- Claim scanner issue found during setup: it scanned `.venv` and a prior failed verification report. The exporter-bridge change excludes generated verification reports and local environment directories while preserving source and viewer scanning.
