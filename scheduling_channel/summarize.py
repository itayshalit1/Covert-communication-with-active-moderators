"""Regenerate tables, confidence intervals, and optional figures from run logs.

Example, from the project directory::

    python -m scheduling_channel.summarize --input results/evaluation --output artifacts --plots

JSON, CSV, and Markdown generation use only the standard library. Plotting is
optional and requires matplotlib. This module never reads private replay data.
Session recovery intervals use independent sessions. Collision intervals use
independent frozen-state pair trials, not individual correlated proposals.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics

from .analysis import (
    clopper_pearson, ideal_pair_statistics, one_sided_upper,
    recommended_cutoff, theoretical_bounds,
)


CONFIG_FIELDS = ("policy", "n", "rounds", "chunk_bits", "cutoff", "probes")
COUNT_FIELDS = (
    "delivered_chunks", "delivered_bits", "chunk_errors", "bit_errors",
    "wrong_key_bit_errors", "wrong_offered_proposals", "equal_proposal_pairs",
    "reference_samples", "prf_evaluations", "proposal_queries", "fallbacks",
)


def read_jsonl(path: Path) -> list[dict]:
    """Read complete records; fail rather than silently discard malformed data."""
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if line.strip():
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as error:
                    raise ValueError(f"Invalid JSON at {path.name}:{line_number}") from error
                if not isinstance(row, dict):
                    raise ValueError(f"Expected an object at {path.name}:{line_number}")
                rows.append(row)
    return rows


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _percentile(values: list[float], fraction: float) -> float:
    """Linearly interpolate between ordered observations (the usual type 7)."""
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    return ordered[lower] + (position - lower) * (ordered[upper] - ordered[lower])


def aggregate_metrics(records: list[dict]) -> list[dict]:
    """Aggregate by experimental cell and mode without pooling configurations.

    Incomplete sessions remain in the full-session recovery denominator. Bit
    and chunk errors are explicitly measured only on delivered material. These
    are descriptive counts; we do not pretend that within-session bits are
    independent Bernoulli trials.
    """
    if not records:
        raise ValueError("No metrics records were found")
    by_group = defaultdict(list)
    seen = set()
    for record in records:
        session_id = record["session_id"]
        if session_id in seen:
            raise ValueError(f"Duplicate session_id {session_id!r}")
        seen.add(session_id)
        if record["mode"] not in {"honest", "covert"}:
            raise ValueError("Unknown experimental mode")
        by_group[(record["cell"], record["mode"])].append(record)
    result = []
    for (cell, mode), rows in sorted(by_group.items()):
        first = rows[0]
        configuration = {field: first[field] for field in CONFIG_FIELDS}
        if any(any(row[field] != value for field, value in configuration.items()) for row in rows):
            raise ValueError(f"Mixed configurations in cell {cell!r}, mode {mode!r}")
        count = len(rows)
        totals = {field: sum(row[field] for row in rows) for field in COUNT_FIELDS}
        complete = sum(bool(row["complete"]) for row in rows)
        successes = sum(bool(row["complete_and_correct"]) for row in rows)
        if any(row["complete_and_correct"] and not row["complete"] for row in rows):
            raise ValueError("An incomplete session cannot count as complete-and-correct")
        elapsed = [row["elapsed_seconds"] for row in rows]
        if any(value < 0 or not math.isfinite(value) for value in elapsed):
            raise ValueError("Session times must be finite and nonnegative")
        low, high = clopper_pearson(successes, count)
        bounds = theoretical_bounds(
            n=first["n"], rounds=first["rounds"], probes=first["probes"],
            chunk_bits=first["chunk_bits"], cutoff=first["cutoff"],
        )
        weighted_inversions = sum(
            row["mean_delivered_inversions"] * row["delivered_chunks"]
            for row in rows if row["mean_delivered_inversions"] is not None
        )
        group = {
            "cell": cell, "mode": mode, **configuration,
            "sessions": count, "complete_sessions": complete,
            "successful_sessions": successes,
            "failed_sessions": count - successes,
            "completion_rate": complete / count,
            "session_recovery_rate": successes / count,
            "session_recovery_ci95": [low, high],
            "session_failure_upper95": one_sided_upper(count - successes, count),
            **totals,
            "bit_error_rate_on_delivered": _ratio(totals["bit_errors"], totals["delivered_bits"]),
            "bit_accuracy_on_delivered": _ratio(totals["delivered_bits"] - totals["bit_errors"], totals["delivered_bits"]),
            "chunk_error_rate_on_delivered": _ratio(totals["chunk_errors"], totals["delivered_chunks"]),
            "wrong_key_bit_accuracy_on_delivered": _ratio(
                totals["delivered_bits"] - totals["wrong_key_bit_errors"], totals["delivered_bits"]
            ),
            "wrong_key_successful_sessions": sum(bool(row["wrong_key_complete_and_correct"]) for row in rows),
            "fallback_rate_per_proposal": _ratio(totals["fallbacks"], totals["proposal_queries"]),
            "reference_draws_per_session_mean": totals["reference_samples"] / count,
            "elapsed_seconds_total": math.fsum(elapsed),
            "elapsed_seconds_mean": statistics.mean(elapsed),
            "elapsed_seconds_median": statistics.median(elapsed),
            "elapsed_seconds_p95": _percentile(elapsed, .95),
            "generation_seconds_mean": statistics.mean(row["generation_seconds"] for row in rows),
            "moderation_seconds_mean": statistics.mean(row["moderation_seconds"] for row in rows),
            "mean_delivered_inversions": _ratio(weighted_inversions, totals["delivered_chunks"]),
            "delivered_bits_per_second": _ratio(totals["delivered_bits"], math.fsum(elapsed)),
            "bounds": bounds,
        }
        result.append(group)
    return result


def collision_rows(raw: list[dict]) -> list[dict]:
    """One row per n/mode; each equality outcome is one independent pair trial.

    The two proposal-error outcomes in a trial share a decoder and target.
    Their error fraction is therefore descriptive, without a 2N-trial CI.
    """
    result = []
    for entry in raw:
        n, trials = entry["n"], entry["trials"]
        ideal = entry.get("ideal") or ideal_pair_statistics(n)
        for mode in ("honest", "covert"):
            events = entry[f"{mode}_collisions"]
            low, high = clopper_pearson(events, trials)
            result.append({
                "n": n, "mode": mode, "trials": trials,
                "observed_collisions": events,
                "observed_collision_probability": events / trials,
                "collision_ci95_low": low, "collision_ci95_high": high,
                "ideal_collision_probability": ideal[f"{mode}_collision_probability"],
                "observed_proposal_error_fraction": (
                    entry["proposal_errors"] / entry["proposals"] if mode == "covert" else None
                ),
                "ideal_mean_proposal_error": ideal["mean_proposal_error"] if mode == "covert" else None,
                "elapsed_seconds_for_honest_and_covert_trials": entry.get("elapsed_seconds"),
            })
    return result


def parameter_rows() -> list[dict]:
    """The planned n=20 rate table; r=6 and 8 remain analytic-only unless run."""
    rows = []
    for bits in (1, 2, 4, 6, 8):
        cutoff = recommended_cutoff(chunk_bits=bits)
        bounds = theoretical_bounds(chunk_bits=bits, cutoff=cutoff)
        rows.append({"n": 20, "rounds": 32, "probes": 4, "chunk_bits": bits,
                     "cutoff": cutoff, **{key: value for key, value in bounds.items() if key != "qualification"}})
    return rows


def _write_csv(path: Path, rows: list[dict], fields=None) -> None:
    if fields is None:
        fields = list(rows[0]) if rows else []
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _flat_group(group: dict) -> dict:
    result = {key: value for key, value in group.items() if key not in {"bounds", "session_recovery_ci95"}}
    result["session_recovery_ci95_low"], result["session_recovery_ci95_high"] = group["session_recovery_ci95"]
    result.update({f"analytic_{key}": value for key, value in group["bounds"].items() if key != "qualification"})
    return result


def _format(value, digits=3):
    return "—" if value is None else f"{value:.{digits}f}"


def _markdown(summary: dict) -> str:
    groups = summary["groups"]
    lines = [
        "# Scheduling experiment measured results", "",
        f"Run status: **{summary['run_status']}**. The records contain {summary['session_records']:,} sessions.", "",
        "This file is generated from saved session metrics. The intervals below use independent sessions; "
        "bits and rounds within a session are not treated as independent trials. "
        "Any aborted session remains a failure in complete-payload recovery.", "",
        "## Session recovery and timing", "",
        "| Cell | Mode | n | Bits/schedule | q | Recovered/session count | Recovery 95% CI | Bit errors/delivered | Mean seconds | Median seconds | p95 seconds |",
        "| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |",
    ]
    for g in groups:
        low, high = g["session_recovery_ci95"]
        lines.append(
            f"| {g['cell']} | {g['mode']} | {g['n']} | {g['chunk_bits']} | {g['probes']} | "
            f"{g['successful_sessions']}/{g['sessions']} | [{low:.5f}, {high:.5f}] | "
            f"{g['bit_errors']}/{g['delivered_bits']} | {g['elapsed_seconds_mean']:.4f} | "
            f"{g['elapsed_seconds_median']:.4f} | {g['elapsed_seconds_p95']:.4f} |"
        )
    workers = summary.get("workers")
    if isinstance(workers, int) and workers > 1:
        timing_context = (
            f"The run used {workers} workers concurrently. Per-session elapsed times therefore include "
            "competition for shared CPU resources and are not isolated single-worker latency measurements."
        )
    elif workers == 1:
        timing_context = "Sessions were measured sequentially with one worker on the recorded machine."
    else:
        timing_context = "The manifest does not specify the worker count; no isolated-latency claim is made."
    lines.extend([
        "", f"Recorded timing definition: {summary.get('timing_definition') or 'Not specified in the manifest.'}", "",
        timing_context + " These are not hardware-independent throughput measurements. "
        "The p95 uses linear interpolation between sorted session observations.", "",
        "## Work, failures, and controls", "",
        "| Cell | Mode | Complete | Draws/session | Fallbacks/proposals | Wrong-key bit accuracy | Wrong-key full recoveries | Mean inversions | 95% upper session failure |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for g in groups:
        lines.append(
            f"| {g['cell']} | {g['mode']} | {g['complete_sessions']}/{g['sessions']} | "
            f"{g['reference_draws_per_session_mean']:,.0f} | {g['fallbacks']}/{g['proposal_queries']} | "
            f"{_format(g['wrong_key_bit_accuracy_on_delivered'], 5)} | {g['wrong_key_successful_sessions']} | "
            f"{_format(g['mean_delivered_inversions'])} | {g['session_failure_upper95']:.5f} |"
        )
    lines.extend([
        "", "Wrong-key results are diagnostics. Honest output ignores the challenge and is not expected to recover it. "
        "The ordering moderator prefers fewer inversions, so its delivered distribution is deliberately biased; "
        "its honest and covert runs must be compared under the same policy. "
        "Fallback frequencies and bit-error fractions are descriptive because events within a session can be correlated.", "",
        "## Analytic quantities distinct from measurements", "",
        "A uniform permutation has Shannon and min-entropy log2(n!), conditional on the fixed public roster and slot order. "
        "Nominal utilization is r/log2(n!), measured against the unmoderated reference source. "
        "The sufficient bounds are tau=Tq(1-2^-r)^L and delta=min(1,T choose(qL,2)/n!). "
        "Add the unquantified PRF advantage to the covertness bound delta and the recovery-loss bound tau+delta. "
        "These are analytic statements, not observed detection or failure probabilities.", "",
        "| Cell | Entropy/schedule | Nominal utilization | Cutoff L | Cutoff bound tau | Collision bound delta |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ])
    seen = set()
    for g in groups:
        if g["cell"] in seen:
            continue
        seen.add(g["cell"])
        b = g["bounds"]
        lines.append(
            f"| {g['cell']} | {b['entropy_bits_per_schedule']:.6f} | {100*b['nominal_utilization']:.3f}% | "
            f"{g['cutoff']} | {b['cutoff_bound']:.6g} | {b['collision_bound']:.6g} |"
        )
    lines.extend([
        "", "A collision bound equal to one is vacuous and does not, by itself, prove insecurity. "
        "The low-entropy collision diagnostic below measures an explicit distinguishing test. "
        "The separate parameter table includes analytic r=6 and r=8 configurations even if they were not run.", "",
        "## Independent frozen-state collision trials", "",
    ])
    if summary["collision_diagnostics"]:
        lines.extend([
            "| n | Mode | Collisions/trials | Observed probability | 95% CI | Ideal prediction |",
            "| ---: | --- | ---: | ---: | --- | ---: |",
        ])
        for row in summary["collision_diagnostics"]:
            lines.append(
                f"| {row['n']} | {row['mode']} | {row['observed_collisions']}/{row['trials']} | "
                f"{row['observed_collision_probability']:.6f} | "
                f"[{row['collision_ci95_low']:.6f}, {row['collision_ci95_high']:.6f}] | "
                f"{row['ideal_collision_probability']:.6f} |"
            )
        lines.extend([
            "", "Each trial samples a fresh key and target, then compares two proposals generated at the same frozen state. "
            "Intervals are separate Clopper–Pearson intervals for the honest and covert equality probabilities. "
            "The ideal predictions average exact bucket expressions over a hidden random function; HMAC is the implemented PRF. "
            "Agreement is an empirical comparison, not an identity between HMAC and a random function.", "",
            "| n | Observed covert proposal-error fraction | Ideal mean proposal error |",
            "| ---: | ---: | ---: |",
        ])
        for row in summary["collision_diagnostics"]:
            if row["mode"] == "covert":
                lines.append(f"| {row['n']} | {row['observed_proposal_error_fraction']:.7f} | {row['ideal_mean_proposal_error']:.7f} |")
        lines.extend(["", "The two proposal errors within a pair are dependent; no confidence interval based on 2N independent errors is asserted."])
    else:
        lines.append("No collision-summary file was present for this run.")
    lines.extend([
        "", "## Scope", "",
        "The moderator observes proposals and selections, but not keys, targets, rejected internal candidates, timing, or work counters. "
        "This is an interface simulation, not process isolation against malicious code. "
        "Recovery measurements do not prove computational indistinguishability or payload secrecy. "
        "Exact source entropy comes from the uniform algorithmic sampler; no neural-model entropy is claimed.", "",
        f"Recorded environment: Python {summary['environment'].get('python', 'unknown')}; "
        f"{summary['environment'].get('platform', 'unknown')}; {summary['environment'].get('processor', 'unknown')}.", "",
        "Input-file SHA-256 hashes and complete numeric aggregates are retained in summary.json.", "",
    ])
    return "\n".join(lines)


def make_plots(summary: dict, output: Path) -> list[str]:
    """Create publication-friendly PNG/PDF figures using recorded measurements."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as error:
        raise RuntimeError("Plot generation requires matplotlib; install it or omit --plots") from error
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "pdf.fonttype": 42, "savefig.dpi": 180})
    generated = []
    candidates = [g for g in summary["groups"] if g["mode"] == "covert" and g["policy"] == "random"
                  and g["n"] == 20 and g["rounds"] == 32 and g["probes"] == 4 and g["chunk_bits"] in (1, 2, 4)]
    by_rate = {}
    for group in candidates:
        rate = group["chunk_bits"]
        # Prefer the explicitly prespecified main condition over any repeated
        # supplementary r=4 cell, then the larger independent sample count.
        priority = (group["cell"] == "main_random", group["sessions"])
        if rate not in by_rate or priority > by_rate[rate][0]:
            by_rate[rate] = (priority, group)
    if by_rate:
        groups = [by_rate[r][1] for r in sorted(by_rate)]
        rates = [g["chunk_bits"] for g in groups]
        fig, axes = plt.subplots(1, 2, figsize=(8.2, 3.3), constrained_layout=True)
        axes[0].plot(rates, [g["reference_draws_per_session_mean"] for g in groups], "o-", color="#16636e")
        axes[0].set(xlabel="Hidden bits per schedule", ylabel="Mean source draws per session", xticks=rates,
                    title="Fixed-work sampling cost")
        axes[1].plot(rates, [g["elapsed_seconds_mean"] for g in groups], "o-", color="#95432c")
        workers = summary.get("workers")
        timing_title = (f"Runtime: {workers} concurrent workers" if isinstance(workers, int) and workers > 1
                        else "Measured runtime (one worker)" if workers == 1 else "Measured runtime")
        axes[1].set(xlabel="Hidden bits per schedule", ylabel="Mean session time (seconds)", xticks=rates,
                    title=timing_title)
        for ax in axes:
            ax.grid(axis="y", alpha=.2)
        fig.suptitle("20 students, 32 schedules, four moderator proposals", fontsize=11)
        for extension in ("png", "pdf"):
            filename = f"rate_cost.{extension}"
            fig.savefig(output / filename)
            generated.append(filename)
        plt.close(fig)
    rows = summary["collision_diagnostics"]
    if rows:
        fig, ax = plt.subplots(figsize=(6.7, 3.8), constrained_layout=True)
        points = list(range(4, 9))
        predictions = [ideal_pair_statistics(n) for n in points]
        for mode, color, offset in (("covert", "#95432c", -.07), ("honest", "#16636e", .07)):
            ax.plot(points, [p[f"{mode}_collision_probability"] for p in predictions],
                    "--", color=color, alpha=.8, label=f"{mode.capitalize()} analytic prediction")
            observed = sorted((r for r in rows if r["mode"] == mode), key=lambda r: r["n"])
            ax.errorbar([r["n"] + offset for r in observed],
                        [r["observed_collision_probability"] for r in observed],
                        yerr=[[r["observed_collision_probability"] - r["collision_ci95_low"] for r in observed],
                              [r["collision_ci95_high"] - r["observed_collision_probability"] for r in observed]],
                        fmt="o", capsize=3, color=color, label=f"{mode.capitalize()} observed, 95% CI")
        # A symmetric log scale displays a zero-event estimate and its upper
        # interval without replacing zero by a made-up positive observation.
        ax.set_yscale("symlog", linthresh=1e-4, linscale=.8)
        ax.set(xlabel="Number of students", ylabel="Probability of identical proposals",
               xticks=points, ylim=(0, .85), title="Two proposals at one frozen state; four-bit target")
        ax.grid(axis="y", alpha=.2)
        ax.legend(fontsize=8, loc="upper right")
        for extension in ("png", "pdf"):
            filename = f"entropy_collision.{extension}"
            fig.savefig(output / filename)
            generated.append(filename)
        plt.close(fig)
    return generated


def summarize(input_dir: Path, output_dir: Path, plots: bool = False) -> dict:
    """Read public/evaluation records and regenerate all requested artifacts."""
    input_dir, output_dir = Path(input_dir), Path(output_dir)
    manifest_path = input_dir / "manifest.json"
    metrics_path = input_dir / "metrics.jsonl"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    records = read_jsonl(metrics_path)
    collision_path = input_dir / "collision_summary.json"
    raw_collision = json.loads(collision_path.read_text(encoding="utf-8")) if collision_path.exists() else []
    if not isinstance(raw_collision, list):
        raise ValueError("collision_summary.json must contain a list")
    inputs = [manifest_path, metrics_path] + ([collision_path] if collision_path.exists() else [])
    summary = {
        "schema_version": 1,
        "run_id": manifest.get("run_id"),
        "run_status": manifest.get("status", "unknown"),
        "session_records": len(records),
        "environment": {key: manifest.get(key) for key in ("python", "platform", "processor")},
        "timing_definition": manifest.get("timing"),
        "workers": manifest.get("plan", {}).get("workers"),
        "input_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
        "groups": aggregate_metrics(records),
        "collision_diagnostics": collision_rows(raw_collision),
        "parameter_table": parameter_rows(),
        "statistical_unit": "independent session for recovery; independent frozen pair trial for collision",
        "interval_method": "Clopper-Pearson, two-sided 95%; session-failure upper limit is one-sided 95%",
        "figures": [],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(output_dir / "summary.csv", [_flat_group(g) for g in summary["groups"]])
    _write_csv(output_dir / "parameter_table.csv", summary["parameter_table"])
    _write_csv(output_dir / "collision_table.csv", summary["collision_diagnostics"], fields=[
        "n", "mode", "trials", "observed_collisions", "observed_collision_probability",
        "collision_ci95_low", "collision_ci95_high", "ideal_collision_probability",
        "observed_proposal_error_fraction", "ideal_mean_proposal_error",
        "elapsed_seconds_for_honest_and_covert_trials",
    ])
    if plots:
        summary["figures"] = make_plots(summary, output_dir)
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (output_dir / "results.md").write_text(_markdown(summary), encoding="utf-8")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("results/evaluation"))
    parser.add_argument("--output", type=Path, default=Path("artifacts"))
    parser.add_argument("--plots", action="store_true")
    args = parser.parse_args(argv)
    summary = summarize(args.input, args.output, args.plots)
    print(f"Summarized {summary['session_records']:,} sessions into {args.output.resolve()}")
    print(f"Input run status: {summary['run_status']}")


if __name__ == "__main__":
    main()
