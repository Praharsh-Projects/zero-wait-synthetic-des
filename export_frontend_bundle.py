"""Export verified ZERO-WAIT DES outputs as a compact static web bundle.

The browser consumes only this bundle. It never executes the DES and it never
receives the raw per-move records or materialized random tape in full.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
from collections import defaultdict
from pathlib import Path
from typing import Any

from run_study import GENERATED, ROOT, sha256
from verify_package import verify, verify_manifest
from zero_wait_des import ARTIFACT_LABEL, STUDY_ID, load_manifest


SCHEMA_VERSION = "1.0"
SUMMARY_BUDGET = 40 * 1024
RUNS_BUDGET = 200 * 1024
TRACE_BUDGET = 250 * 1024
DEFAULT_SEEDS = {1}
RUN_FIELDS = [
    "condition",
    "seed",
    "policy",
    "status",
    "completed_moves",
    "inter_cycle_dwell_s_per_move",
    "completion_time_s",
    "effective_moves_per_hour",
    "staged_vehicle_holding_s",
    "stage_misses",
    "fallbacks",
    "reservations",
    "stage_successes",
    "blocked_task_recoveries",
    "yard_queue_wait_s",
    "max_stage_occupancy",
]
INTEGER_FIELDS = {
    "seed",
    "completed_moves",
    "stage_misses",
    "fallbacks",
    "reservations",
    "stage_successes",
    "blocked_task_recoveries",
    "max_stage_occupancy",
}
METRIC_DIRECTIONS = {
    "inter_cycle_dwell_s_per_move": "lower_is_better",
    "completion_time_s": "lower_is_better",
    "effective_moves_per_hour": "higher_is_better",
    "staged_vehicle_holding_s": "descriptive_cost",
    "stage_misses": "lower_is_better",
    "fallbacks": "lower_is_better",
    "blocked_task_recoveries": "descriptive_event_count",
}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def number(value: str) -> int | float:
    parsed = float(value)
    return int(parsed) if parsed.is_integer() else parsed


def optional_number(value: str) -> float | None:
    return round(float(value), 2) if value not in ("", None) else None


def stable_json(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("utf-8")


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(stable_json(value))


def deterministic_timestamp(study_id: str) -> str:
    match = re.search(r"(\d{4})_(\d{2})_(\d{2})$", study_id)
    if not match:
        raise ValueError(f"Study ID has no deterministic date suffix: {study_id}")
    year, month, day = match.groups()
    return f"{year}-{month}-{day}T00:00:00Z"


def source_hashes() -> dict[str, str]:
    return {
        name: f"sha256:{sha256(GENERATED / name)}"
        for name in ("raw_per_move.csv", "raw_per_run.csv", "paired_summary.csv", "study_metadata.json")
    }


def verify_export_preconditions() -> None:
    report_path = GENERATED / "VERIFICATION_REPORT.json"
    failures_path = GENERATED / "failure_records.json"
    if not report_path.exists() or not failures_path.exists():
        raise RuntimeError("Verified generated outputs are required before exporting")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    failures = json.loads(failures_path.read_text(encoding="utf-8"))
    current = verify()
    errors = list(current["errors"])
    if not report.get("passed"):
        errors.append("generated/VERIFICATION_REPORT.json is not passing")
    if report.get("artifact_label") != ARTIFACT_LABEL:
        errors.append("Verification report artifact label is incorrect")
    if failures.get("failures"):
        errors.append("Failure records are present")
    errors.extend(verify_manifest(GENERATED, GENERATED / "SHA256_MANIFEST.csv"))
    if errors:
        raise RuntimeError("Export refused because verification failed: " + "; ".join(errors))


def read_summary() -> dict[str, Any]:
    manifest = load_manifest()
    metadata = json.loads((GENERATED / "study_metadata.json").read_text(encoding="utf-8"))
    by_condition: dict[str, dict[str, Any]] = defaultdict(dict)
    for row in read_csv(GENERATED / "paired_summary.csv"):
        metric = row["metric"]
        r0 = float(row["r0_mean"])
        r1 = float(row["r1_mean"])
        by_condition[row["condition"]][metric] = {
            "r0_mean": r0,
            "r1_mean": r1,
            "paired_difference": float(row["paired_difference"]),
            "difference_definition": row["difference_definition"],
            "direction": METRIC_DIRECTIONS[metric],
            "relative_change_pct": round(((r1 - r0) / r0) * 100.0, 6) if r0 else None,
            "bootstrap_lower": float(row["bootstrap_lower"]),
            "bootstrap_upper": float(row["bootstrap_upper"]),
            "pairs": int(row["pairs"]),
        }

    moves = read_csv(GENERATED / "raw_per_move.csv")
    r0 = [row for row in moves if row["condition"] == "nominal" and row["policy"] == "R0_REACTIVE" and row["included_in_dwell_metric"] == "1"]
    staged = [row for row in moves if row["condition"] == "nominal" and row["policy"] == "R1_ZERO_WAIT" and row["handoff_kind"] == "staged"]
    fallback = [row for row in moves if row["condition"] == "nominal" and row["policy"] == "R1_ZERO_WAIT" and row["handoff_kind"] == "fallback"]
    if not r0 or not staged or not fallback:
        raise RuntimeError("Nominal mechanism decomposition cannot be constructed")

    average = lambda rows, field: sum(float(row[field]) for row in rows) / len(rows)
    mechanism = {
        "nominal": {
            "r0": {
                "presentation_s": round(average(r0, "presentation_s"), 6),
                "final_handoff_s": round(average(r0, "common_final_handoff_s"), 6),
                "dwell_s": round(average(r0, "inter_cycle_dwell_s"), 6),
            },
            "r1_staged": {
                "moves": len(staged),
                "dwell_s": round(average(staged, "inter_cycle_dwell_s"), 6),
            },
            "r1_fallback": {
                "moves": len(fallback),
                "dwell_s": round(average(fallback, "inter_cycle_dwell_s"), 6),
            },
            "explanation": "When staging succeeds the vehicle-presentation primitive completes before the crane finishes and leaves the critical path; on fallback the move reverts to reactive timing.",
            "limitations": "The model does not represent road-lane conflicts, upstream queue storage, cancellation costs, or spatial conflicts beyond the single stage position.",
        }
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "artifact_label": ARTIFACT_LABEL,
        "study_id": STUDY_ID,
        "generated_at": deterministic_timestamp(STUDY_ID),
        "source_hashes": source_hashes(),
        "study": {
            "planned_runs": metadata["planned_runs"],
            "completed_runs": metadata["completed_runs"],
            "failed_runs": metadata["failed_runs"],
            "conditions": list(manifest["conditions"]),
            "policies": [
                {"id": "R0_REACTIVE", "label": "Reactive baseline"},
                {"id": "R1_ZERO_WAIT", "label": "ZERO-WAIT staging"},
            ],
            "replications_per_condition": manifest["replications_per_condition"],
            "moves_per_replication": manifest["moves_per_replication"],
            "dwell_denominator": 119,
            "resources": manifest["resources"],
            "controller": manifest["controller"],
            "distributions_seconds": manifest["distributions_seconds"],
        },
        "conditions": {
            condition: {"description": manifest["conditions"][condition]["description"], "metrics": metrics}
            for condition, metrics in by_condition.items()
        },
        "mechanism": mechanism,
        "boundary": {
            "label": ARTIFACT_LABEL,
            "permitted_descriptions": [
                "offline synthetic discrete-event simulation",
                "synthetic development evidence",
                "paired simulated scenario summaries",
                "future native CHESSCON validation remains required",
            ],
            "statement": "Offline synthetic DES only; not a terminal, field, or native simulation-platform result. Future native validation remains required.",
        },
    }


def read_runs() -> dict[str, Any]:
    rows = []
    for source in sorted(read_csv(GENERATED / "raw_per_run.csv"), key=lambda row: (row["condition"], int(row["seed"]), row["policy"])):
        values: list[Any] = []
        for field in RUN_FIELDS:
            value = source[field]
            values.append(value if field in {"condition", "policy", "status"} else (int(float(value)) if field in INTEGER_FIELDS else float(value)))
        rows.append(values)
    return {"schema_version": SCHEMA_VERSION, "artifact_label": ARTIFACT_LABEL, "fields": RUN_FIELDS, "rows": rows}


def move_flags(row: dict[str, str]) -> list[str]:
    flags = []
    if int(row["stage_miss"]):
        flags.append("stage_miss")
    if int(row["fallback"]):
        flags.append("fallback")
    if int(row["blocked_task_recovery"]):
        flags.append("blocked_recovery")
    if float(row["vehicle_delay_s"]) > 0:
        flags.append("vehicle_delayed")
    if float(row["task_block_release_s"]) > float(row["task_block_start_s"]):
        flags.append("task_blocked")
    return flags


def compact_move(row: dict[str, str]) -> dict[str, Any]:
    return {
        "n": int(row["service_order"]), "task": int(row["task_id"]), "veh": int(row["vehicle_id"]), "kind": row["handoff_kind"],
        "demand": optional_number(row["task_demand_s"]), "svc_start": optional_number(row["sts_service_start_s"]),
        "svc_end": optional_number(row["sts_service_end_s"]), "svc": optional_number(row["crane_service_s"]),
        "dwell": optional_number(row["inter_cycle_dwell_s"]), "in_dwell": bool(int(row["included_in_dwell_metric"])),
        "present": optional_number(row["presentation_s"]), "handoff": optional_number(row["common_final_handoff_s"]),
        "approach": optional_number(row["approach_arrival_s"]), "reserve": optional_number(row["reservation_evaluation_s"]),
        "stage_in": optional_number(row["stage_arrival_s"]), "stage_wait": optional_number(row["stage_wait_s"]),
        "yard_arr": optional_number(row["yard_arrival_s"]), "yard_start": optional_number(row["yard_start_s"]),
        "yard_q": optional_number(row["yard_queue_wait_s"]), "yard_svc": optional_number(row["yard_service_s"]),
        "yard_out": optional_number(row["yard_delivery_s"]), "veh_return": optional_number(row["vehicle_return_s"]),
        "loaded_travel": optional_number(row["loaded_travel_s"]), "empty_travel": optional_number(row["empty_travel_s"]),
        "ticks": int(row["controller_evaluations_this_cycle"]), "flags": move_flags(row),
        "delay": optional_number(row["vehicle_delay_s"]), "block_start": optional_number(row["task_block_start_s"]),
        "block_release": optional_number(row["task_block_release_s"]),
    }


def select_disruption_seed(moves: list[dict[str, str]]) -> int:
    recovery_counts: dict[int, int] = defaultdict(int)
    for row in moves:
        if row["condition"] == "disruption" and row["policy"] == "R1_ZERO_WAIT":
            recovery_counts[int(row["seed"])] += int(row["blocked_task_recovery"])
    return min(((-count, seed) for seed, count in recovery_counts.items()))[1]


def build_trace(condition: str, seed: int, moves: list[dict[str, str]], runs: list[dict[str, str]]) -> dict[str, Any]:
    policies: dict[str, Any] = {}
    horizon = 0.0
    for policy in ("R0_REACTIVE", "R1_ZERO_WAIT"):
        policy_moves = sorted(
            [row for row in moves if row["condition"] == condition and int(row["seed"]) == seed and row["policy"] == policy],
            key=lambda row: int(row["service_order"]),
        )
        if len(policy_moves) != 120 or sum(int(row["included_in_dwell_metric"]) for row in policy_moves) != 119:
            raise RuntimeError(f"Trace invariant failed for {condition}/seed {seed}/{policy}")
        run = next(row for row in runs if row["condition"] == condition and int(row["seed"]) == seed and row["policy"] == policy)
        compact = [compact_move(row) for row in policy_moves]
        policies[policy] = {"run": {field: (int(float(run[field])) if field in INTEGER_FIELDS else float(run[field])) for field in RUN_FIELDS if field not in {"condition", "policy", "status"}}, "moves": compact}
        horizon = max(horizon, max(move["veh_return"] or 0.0 for move in compact), max(move["svc_end"] or 0.0 for move in compact))
    return {
        "schema_version": SCHEMA_VERSION,
        "artifact_label": ARTIFACT_LABEL,
        "condition": condition,
        "seed": seed,
        "horizon_s": round(horizon, 2),
        "vehicles": [1, 2, 3, 4, 5],
        "policies": policies,
    }


def assert_summary_matches_source(summary: dict[str, Any]) -> None:
    for row in read_csv(GENERATED / "paired_summary.csv"):
        metric = summary["conditions"][row["condition"]]["metrics"][row["metric"]]
        for field in ("r0_mean", "r1_mean", "paired_difference", "bootstrap_lower", "bootstrap_upper"):
            if abs(metric[field] - float(row[field])) > 1e-9:
                raise RuntimeError(f"Summary round-trip mismatch for {row['condition']}/{row['metric']}/{field}")


def build_manifest(output: Path, traces: list[dict[str, Any]], selected_disruption_seed: int) -> dict[str, Any]:
    files = []
    for path in sorted(output.rglob("*.json")):
        relative = path.relative_to(output).as_posix()
        if relative == "bundle_manifest.json":
            continue
        files.append({"path": relative, "bytes": path.stat().st_size, "sha256": sha256(path)})
    return {
        "schema_version": SCHEMA_VERSION,
        "artifact_label": ARTIFACT_LABEL,
        "study_id": STUDY_ID,
        "generated_at": deterministic_timestamp(STUDY_ID),
        "exporter_version": "1.0",
        "files": files,
        "traces": traces,
        "source_verification": {
            "verification_report_passed": True,
            "claim_scan_violations": 0,
            "raw_runs": 180,
            "raw_moves": 21600,
            "selected_disruption_seed": selected_disruption_seed,
        },
    }


def enforce_budgets(output: Path) -> None:
    budgets = {"summary.json": SUMMARY_BUDGET, "runs.json": RUNS_BUDGET}
    for relative, budget in budgets.items():
        if (output / relative).stat().st_size > budget:
            raise RuntimeError(f"Bundle budget exceeded: {relative}")
    for path in (output / "traces").glob("*.json"):
        if path.stat().st_size > TRACE_BUDGET:
            raise RuntimeError(f"Bundle budget exceeded: {path.name}")


def export_bundle(output: Path, extra_seeds: set[int] | None = None) -> dict[str, Any]:
    verify_export_preconditions()
    moves = read_csv(GENERATED / "raw_per_move.csv")
    runs = read_csv(GENERATED / "raw_per_run.csv")
    summary = read_summary()
    assert_summary_matches_source(summary)
    if output.exists():
        shutil.rmtree(output)
    (output / "traces").mkdir(parents=True)
    write_json(output / "summary.json", summary)
    write_json(output / "runs.json", read_runs())

    selected_disruption_seed = select_disruption_seed(moves)
    selected_seeds = DEFAULT_SEEDS | (extra_seeds or set())
    trace_entries: list[dict[str, Any]] = []
    for condition in ("nominal", "congestion", "disruption"):
        for seed in sorted(selected_seeds):
            trace = build_trace(condition, seed, moves, runs)
            relative = f"traces/{condition}_seed{seed:02d}.json"
            write_json(output / relative, trace)
            trace_entries.append({"condition": condition, "seed": seed, "path": relative, "default": seed == 1})
    if selected_disruption_seed not in selected_seeds:
        trace = build_trace("disruption", selected_disruption_seed, moves, runs)
        relative = f"traces/disruption_seed{selected_disruption_seed:02d}.json"
        write_json(output / relative, trace)
        trace_entries.append({"condition": "disruption", "seed": selected_disruption_seed, "path": relative, "default": False, "reason": "highest blocked_task_recoveries"})
    enforce_budgets(output)
    bundle_manifest = build_manifest(output, trace_entries, selected_disruption_seed)
    write_json(output / "bundle_manifest.json", bundle_manifest)
    return bundle_manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", nargs="*", type=int, default=[])
    parser.add_argument("--out", type=Path, default=ROOT / "web_bundle")
    args = parser.parse_args()
    manifest = export_bundle(args.out, set(args.seeds))
    print(json.dumps({"output": str(args.out), "files": len(manifest["files"]), "traces": len(manifest["traces"])}, sort_keys=True))


if __name__ == "__main__":
    main()
