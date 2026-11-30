"""Write a concise report section from completed, audited evaluation artifacts.

From the project directory, after auditing and summarizing both result sets::

    python -m scheduling_channel.write_report --input artifacts --output report \
        --results results/evaluation --timing artifacts/timing \
        --timing-results results/timing

The helper never reads keys or private transcripts. It refuses incomplete runs,
missing/pending audits, stale summaries, or concurrent timing benchmarks. The
Markdown and LaTeX files contain the same measured facts. Raw parallel-session
wall times are never substituted for isolated sequential timing measurements.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from .audit import PUBLIC_AUDIT_FILES


POLICIES = ("forward", "random", "ordering")
POLICY_LABELS = {"forward": "Forward", "random": "Random", "ordering": "Ordering"}


def require(condition: bool, message: str) -> None:
    """Use explicit validation rather than assertions that -O could disable."""
    if not condition:
        raise ValueError(message)


def load_verified_summary(artifacts: Path, results: Path, *, timing: bool = False):
    """Tie a summary to completed source records and a successful local audit.

    An audit certifies the stored records before publication; regenerating this
    prose does not require access to its private replay keys. Hashes prevent
    accidentally combining stale summaries with a different source directory.
    """
    artifacts, results = Path(artifacts), Path(results)
    summary = json.loads((artifacts / "summary.json").read_text(encoding="utf-8"))
    manifest = json.loads((results / "manifest.json").read_text(encoding="utf-8"))
    audit_path = results / "audit.json"
    require(audit_path.is_file(), f"Audit {results} before generating report prose")
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    require(summary.get("run_status") == "complete", "Summary belongs to an incomplete run")
    require(manifest.get("status") == "complete", "Source manifest is not complete")
    require(audit.get("passed") is True, "Source audit did not pass")
    require(isinstance(manifest.get("run_id"), str) and bool(manifest["run_id"]), "Source run ID is missing")
    require(summary.get("run_id") == manifest.get("run_id"), "Summary and source run IDs differ")
    require(audit.get("run_id") == manifest["run_id"], "Audit and source run IDs differ")
    audit_hashes = audit.get("input_sha256", {})
    require(isinstance(audit_hashes, dict), "Audit source hashes must be a mapping")
    present_inputs = {name for name in PUBLIC_AUDIT_FILES if (results / name).is_file()}
    required_inputs = set(PUBLIC_AUDIT_FILES[:3])
    if manifest["plan"].get("collision_trials_per_n", 0):
        required_inputs.update(PUBLIC_AUDIT_FILES[3:])
    require(required_inputs <= present_inputs, "Required audited public inputs are missing")
    require(set(audit_hashes) == present_inputs, "Audit lacks required public source hashes or has unexpected hashes")
    for filename, expected in audit_hashes.items():
        observed = hashlib.sha256((results / filename).read_bytes()).hexdigest()
        require(observed == expected, f"Audit is stale or mismatched: {filename}")
    hashes = summary.get("input_sha256", {})
    require(isinstance(hashes, dict), "Summary source hashes must be a mapping")
    require({"manifest.json", "metrics.jsonl"} <= set(hashes), "Summary lacks required source hashes")
    for filename, expected in hashes.items():
        require(Path(filename).name == filename, "Summary hash names must be simple filenames")
        require(filename in audit_hashes and expected == audit_hashes[filename],
                f"Summary and audit source hashes differ: {filename}")
        source = results / filename
        require(source.is_file(), f"Missing summarized source file: {filename}")
        observed = hashlib.sha256(source.read_bytes()).hexdigest()
        require(observed == expected, f"Summary is stale or mismatched: {filename}")
    groups = summary.get("groups", [])
    require(bool(groups), "No summarized experimental groups")
    identities = [(group["cell"], group["mode"]) for group in groups]
    require(len(set(identities)) == len(identities), "Duplicate summarized cell/mode groups")
    require(all(group["mode"] in {"honest", "covert"} for group in groups), "Invalid summarized mode")
    count = sum(group["sessions"] for group in groups)
    require(count == summary.get("session_records") == audit.get("sessions"),
            "Summary and audit session counts differ")
    plan = manifest["plan"]
    if timing:
        require(plan.get("workers", 1) == 1, "Report latency requires a sequential timing benchmark")
        require("concurrent" not in str(manifest.get("timing", "")).lower(),
                "Concurrent session times cannot serve as the sequential benchmark")
    else:
        require(plan.get("suite") == "full", "Report requires the completed full evaluation suite")
        require("collision_summary.json" in hashes, "Full summary lacks diagnostic provenance")
        require(audit.get("collision_trials") == 3 * plan.get("collision_trials_per_n", 0) > 0,
                "Full diagnostic trial audit is absent or incomplete")
        require(audit.get("enumerated_bucket_domains") == 60, "Enumerated-domain audit is incomplete")
    return summary, manifest


def _group(summary: dict, *, policy: str, mode: str, main: bool) -> dict:
    candidates = [group for group in summary["groups"]
                  if group["policy"] == policy and group["mode"] == mode
                  and (not main or group["cell"] == f"main_{policy}")]
    require(len(candidates) == 1, f"Expected one {'main ' if main else ''}{policy}/{mode} group")
    group = candidates[0]
    expected = {"n": 20, "rounds": 32, "chunk_bits": 4, "cutoff": 183,
                "probes": 1 if policy == "forward" else 4}
    require(all(group.get(key) == value for key, value in expected.items()),
            f"Unexpected primary/timing configuration in {group['cell']}")
    return group


def _total(groups, field: str):
    return sum(group[field] for group in groups)


def _percent(value: float, places: int = 2) -> str:
    return f"{100 * value:.{places}f}%"


def _count(value: int) -> str:
    return f"{value:,}"


def _recoveries(group: dict) -> str:
    return f"{group['successful_sessions']}/{group['sessions']}"


def _escape_tex(text: str) -> str:
    replacements = {
        "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$",
        "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
        "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    }
    return "".join(replacements.get(character, character) for character in text)


def build_report(summary: dict, manifest: dict, timing=None, timing_manifest=None):
    """Render both formats from one sequence of measured factual paragraphs."""
    primary = {policy: _group(summary, policy=policy, mode="covert", main=True) for policy in POLICIES}
    honest = {policy: _group(summary, policy=policy, mode="honest", main=True) for policy in POLICIES}
    for policy in POLICIES:
        require(primary[policy]["sessions"] == honest[policy]["sessions"], "Unequal primary control counts")
    time_groups = ({policy: _group(timing, policy=policy, mode="covert", main=False) for policy in POLICIES}
                   if timing is not None else {})
    if timing is not None:
        for policy in POLICIES:
            control = _group(timing, policy=policy, mode="honest", main=False)
            require(control["sessions"] == time_groups[policy]["sessions"], "Unequal timing-control counts")
    primary_groups, honest_groups = list(primary.values()), list(honest.values())
    random_group = primary["random"]
    bounds = random_group["bounds"]
    rates = sorted((group for group in summary["groups"]
                    if group["mode"] == "covert" and group["cell"].startswith("rate_")),
                   key=lambda group: group["chunk_bits"])
    entropy_groups = sorted((group for group in summary["groups"]
                             if group["mode"] == "covert" and group["cell"].startswith("entropy_")),
                            key=lambda group: group["n"])
    require([group["chunk_bits"] for group in rates] == [1, 2], "Expected supplementary rates 1 and 2")
    require([group["n"] for group in entropy_groups] == [4, 6, 8, 12, 16], "Expected five entropy-sweep cells")
    supplemental = rates + entropy_groups
    collisions = {(row["n"], row["mode"]): row for row in summary["collision_diagnostics"]}
    require(set(collisions) == {(n, mode) for n in (4, 6, 8) for mode in ("honest", "covert")},
            "Expected honest/covert collision results for 4, 6, and 8 students")
    for n in (4, 6, 8):
        require(collisions[n, "honest"]["trials"] == collisions[n, "covert"]["trials"],
                "Unmatched collision trial counts")

    nodes = []

    def heading(text):
        nodes.append(("heading", text))

    def paragraph(text):
        nodes.append(("paragraph", text))

    paragraph(
        "We implemented the shared-secret sampling construction using a controlled scheduling task. "
        "The experiment measures recovery, computational cost, and the fraction of a precisely known "
        "reference entropy used for communication. The sender assigns students to a teacher's ordered "
        "meeting slots; every student appears exactly once. The source is algorithmic and requires no "
        "neural model or training."
    )
    heading("Experimental setup")
    paragraph(
        "For n students, the honest source draws a uniform integer in [0,n!) using operating-system-backed "
        "bounded-integer rejection and converts it to a lexicographically ranked permutation. "
        "This bijection makes all n! schedules equiprobable. Each schedule has one compact ASCII JSON "
        "encoding, with array positions identifying public meeting slots. Candidates are independent "
        "draws with replacement. The main setting uses n=20 and T=32 independent scheduling instances."
    )
    nodes.append(("equation", r"\begin{aligned}" + "\n"
                  + r"H(D_t)=H_\infty(D_t)&=\log_2(20!)\approx61.0774,\\" + "\n"
                  + r"\rho&=\frac{4}{\log_2(20!)}\approx0.06549." + "\n"
                  + r"\end{aligned}"))
    paragraph(
        f"Each session carries {bounds['payload_bits']} independently uniform hidden bits, four per schedule; "
        f"the nominal utilization is {_percent(bounds['nominal_utilization'])}. Its denominator is the "
        "unmoderated reference entropy. Alice and Bob share a fresh 256-bit key, and Alice receives an "
        "independent challenge after setup. HMAC-SHA-256 assigns four-bit labels to exact candidate bytes "
        "and framed session, configuration, direction, turn, and delivered-history fields."
    )
    paragraph(
        "For every proposal, Alice generates and labels all L=183 candidates, returning the first matching "
        "schedule or the final candidate if none matches. A fallback is a failed proposal; it causes "
        "a decoding error only if selected for delivery. Probes leave the target and history frozen; only delivery advances them. "
        "Bob decodes the selected schedule using the shared key and public history. Forwarding requests "
        "one proposal; random selection chooses uniformly among four; ordering selection chooses the "
        "schedule with the fewest out-of-order student pairs among four proposals, breaking ties by index. Ordering is an intentional public "
        "preference, so its covert and honest outputs are compared under the same selection policy."
    )
    paragraph(
        f"The primary evaluation contains {_count(_total(primary_groups, 'sessions'))} covert sessions "
        f"and {_count(_total(honest_groups, 'sessions'))} honest controls: "
        + ", ".join(f"{primary[policy]['sessions']} per arm for {policy}" for policy in POLICIES)
        + f". An additional {_count(_total(supplemental, 'sessions'))} covert sessions and matching "
        "controls cover lower payload rates and smaller rosters. Keys, challenges, source draws, and "
        "moderator randomness are fresh across sessions. Honest generation ignores its evaluation "
        "challenge, and a separate wrong-key receiver supplies a diagnostic control. Pilot and timing "
        "sessions are excluded from these reliability counts."
    )
    heading("Recovery and cost")
    paragraph(
        f"The primary covert runs recovered {_count(_total(primary_groups, 'successful_sessions'))}/"
        f"{_count(_total(primary_groups, 'sessions'))} complete payloads, with "
        f"{_count(_total(primary_groups, 'chunk_errors'))} incorrect delivered "
        f"{'chunk' if _total(primary_groups, 'chunk_errors') == 1 else 'chunks'} and "
        f"{_count(_total(primary_groups, 'bit_errors'))} errors among "
        f"{_count(_total(primary_groups, 'delivered_bits'))} delivered bits "
        f"(BER {_percent(_total(primary_groups, 'bit_errors') / _total(primary_groups, 'delivered_bits'), 4)}). "
        f"They completed {_count(_total(primary_groups, 'complete_sessions'))} sessions and recorded "
        f"{_count(_total(primary_groups, 'fallbacks'))} fallbacks among "
        f"{_count(_total(primary_groups, 'proposal_queries'))} proposals. The table separates "
        "complete recovery from proposal failures, including proposals that were not delivered."
    )
    headers = ["Moderator", "q", "Recovered", "Bit errors", "Fallbacks"]
    if time_groups:
        headers.append("Median (s)")
    rows = []
    for policy in POLICIES:
        group = primary[policy]
        row = [POLICY_LABELS[policy], str(group["probes"]), _recoveries(group),
               str(group["bit_errors"]), str(group["fallbacks"])]
        if time_groups:
            row.append(f"{time_groups[policy]['elapsed_seconds_median']:.4f}")
        rows.append(row)
    caption = "Primary covert scheduling results. Bit errors count delivered payload bits; fallbacks count all offered proposals."
    if time_groups:
        caption += " Median times come from a separate sequential benchmark, not the concurrent evaluation."
    nodes.append(("table", (headers, rows, caption)))

    honest_bits = _total(honest_groups, "delivered_bits")
    covert_bits = _total(primary_groups, "delivered_bits")
    paragraph(
        f"Honest controls recovered {_count(_total(honest_groups, 'successful_sessions'))}/"
        f"{_count(_total(honest_groups, 'sessions'))} full challenges and had "
        f"{_percent(1 - _total(honest_groups, 'bit_errors') / honest_bits)} bit accuracy. "
        f"Wrong-key decoding of covert sessions had "
        f"{_percent(1 - _total(primary_groups, 'wrong_key_bit_errors') / covert_bits)} bit accuracy "
        f"and {_count(_total(primary_groups, 'wrong_key_successful_sessions'))} full recoveries. "
        f"For random selection, {_recoveries(random_group)} sessions recovered completely; its "
        f"one-sided 95% Clopper-Pearson upper bound on session failure is "
        f"{_percent(random_group['session_failure_upper95'], 3)}. Sessions, rather than their correlated "
        "bits, are the independent trials for this interval."
    )
    workers = manifest["plan"].get("workers", 1)
    python_version = str(summary.get("environment", {}).get("python", "recorded in the manifest"))
    timing_text = (
        f"The evaluation used Python {python_version} on a CPU with {workers} worker "
        f"{'process' if workers == 1 else 'processes'}. "
    )
    if time_groups:
        counts = {group["sessions"] for group in time_groups.values()}
        repeats = (f"{next(iter(counts))} independent honest/covert pairs per policy" if len(counts) == 1 else
                   ", ".join(f"{time_groups[p]['sessions']} pairs for {p}" for p in POLICIES))
        timing_text += (
            f"We measured latency separately using {repeats}, executed sequentially. "
            "The table reports median covert-session times from that benchmark. "
        )
    else:
        timing_text += "No separate sequential latency measurement is included here. "
    timing_text += (
        "Timers include sampling, selection, decoding, and evaluator instrumentation, but exclude "
        "initialization and file output. Concurrent evaluation times include CPU contention. "
        f"Fixed work requires {_count(round(primary['forward']['reference_draws_per_session_mean']))} "
        f"source draws per forwarding session and {_count(round(random_group['reference_draws_per_session_mean']))} "
        "per four-proposal session. "
        f"The {_percent(bounds['nominal_utilization'])} nominal density excludes the entropy and work of "
        "discarded candidates; counting all draws gives the nominal sampling efficiency "
        f"r/(qL)={random_group['chunk_bits']}/({random_group['probes']}*{random_group['cutoff']})="
        f"{bounds['bits_per_raw_candidate']:.5f} payload bits per generated schedule."
    )
    paragraph(timing_text)
    heading("Entropy and collision diagnostics")
    rate_sentence = "; ".join(
        f"r={group['chunk_bits']}: {_recoveries(group)} recovered, "
        f"{_percent(group['bounds']['nominal_utilization'])} utilization, "
        f"{_count(round(group['reference_draws_per_session_mean']))} draws/session"
        for group in rates
    )
    entropy_sentence = ", ".join(
        f"n={group['n']}: {_recoveries(group)}" for group in entropy_groups
    )
    paragraph(
        f"The lower-rate sweep gave {rate_sentence}. The smaller-roster sweep retained r=4 and L=183; "
        f"complete recovery was {entropy_sentence}. Increasing payload width raises nominal utilization "
        "but increases rejection-sampling cost, while decreasing roster size increases repeated candidates "
        "and can leave some target values without any matching schedule."
    )
    collision_sentences = []
    for n in (4, 6, 8):
        covert, control = collisions[n, "covert"], collisions[n, "honest"]
        collision_sentences.append(
            f"For n={n}, {_count(covert['observed_collisions'])}/{_count(covert['trials'])} covert "
            f"pairs and {_count(control['observed_collisions'])}/{_count(control['trials'])} honest "
            f"pairs were identical; the ideal probabilities are "
            f"{covert['ideal_collision_probability']:.6g} and {control['ideal_collision_probability']:.6g}."
        )
    paragraph(
        "We separately requested two proposals at a frozen state with a fresh key and target per trial. "
        + " ".join(collision_sentences)
        + " At n=8, the ideal collision events are rare, so these finite trial counts provide limited "
        "precision; zero or few observed collisions would not certify absence of a channel."
    )
    heading("Interpretation and limitations")
    paragraph(
        f"For the main four-proposal configuration, the sufficient cutoff term is "
        f"{bounds['cutoff_bound']:.6g} and the collision term is {bounds['collision_bound']:.6g}. "
        "The theoretical recovery loss includes both terms and the PRF advantage; the covertness bound "
        "includes the collision and PRF terms. These calculations are distinct from measured reliability. "
        "The implementation and replay audit establish operation and record consistency, while the "
        "small-source diagnostic illustrates a concrete detection mechanism. In particular, the "
        "six-student condition shows why successful recovery alone does not establish covertness. They do not empirically "
        "prove computational indistinguishability. The moderator can select only unchanged current "
        "proposals; rewriting, replacement, timing observations, and hostile process-memory access "
        "are outside the evaluated model."
    )

    markdown = ["# Implementation and evaluation", ""]
    latex = [r"\section{Implementation and evaluation}", r"\label{sec:uniform-scheduling-evaluation}", ""]
    for kind, content in nodes:
        if kind == "heading":
            markdown.extend([f"## {content}", ""])
            latex.extend([r"\subsection{" + _escape_tex(content) + "}", ""])
        elif kind == "paragraph":
            markdown.extend([content, ""])
            latex.extend([_escape_tex(content), ""])
        elif kind == "equation":
            markdown.extend([r"\[", content, r"\]", ""])
            latex.extend([r"\[", content, r"\]", ""])
        elif kind == "table":
            table_headers, table_rows, table_caption = content
            markdown.append("| " + " | ".join(table_headers) + " |")
            markdown.append("| " + " | ".join(["---"] + ["---:"] * (len(table_headers) - 1)) + " |")
            markdown.extend("| " + " | ".join(row) + " |" for row in table_rows)
            markdown.extend(["", table_caption, ""])
            latex.extend([r"\begin{table}[t]", r"\centering", r"\small",
                          r"\setlength{\tabcolsep}{3pt}",
                          r"\begin{tabular}{@{}l" + "r" * (len(table_headers) - 1) + "@{}}",
                          r"\hline", " & ".join(map(_escape_tex, table_headers)) + r" \\", r"\hline"])
            latex.extend(" & ".join(map(_escape_tex, row)) + r" \\" for row in table_rows)
            latex.extend([r"\hline", r"\end{tabular}", r"\caption{" + _escape_tex(table_caption) + "}",
                          r"\label{tab:uniform-scheduling-primary}", r"\end{table}", ""])
    provenance = f"Generated from audited evaluation run {summary['run_id']}."
    if timing is not None:
        provenance += f" Sequential timing run: {timing['run_id']}."
    markdown.extend(["<!-- " + provenance + " -->", ""])
    latex.extend(["% " + provenance, ""])
    return "\n".join(markdown), "\n".join(latex)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("artifacts"))
    parser.add_argument("--output", type=Path, default=Path("report"))
    parser.add_argument("--results", type=Path, default=Path("results/evaluation"))
    parser.add_argument("--timing", type=Path, help="Optional summarized sequential benchmark")
    parser.add_argument("--timing-results", type=Path, default=Path("results/timing"))
    args = parser.parse_args(argv)
    try:
        summary, manifest = load_verified_summary(args.input, args.results)
        timing = timing_manifest = None
        if args.timing is not None:
            timing, timing_manifest = load_verified_summary(args.timing, args.timing_results, timing=True)
        markdown, latex = build_report(summary, manifest, timing, timing_manifest)
    except (ValueError, KeyError, OSError) as error:
        parser.error(str(error))
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "implementation.md").write_text(markdown, encoding="utf-8")
    (args.output / "implementation.tex").write_text(latex, encoding="utf-8")
    print(f"Wrote report section to {args.output.resolve()}")


if __name__ == "__main__":
    main()
