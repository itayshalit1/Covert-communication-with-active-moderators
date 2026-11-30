# Covert communication through uniform meeting schedules

This experiment implements a shared-secret rejection-sampling channel against a moderator that can request several proposals and choose one unchanged proposal for delivery. The legitimate task is to assign a teacher's meeting slots to students uniformly at random. Because every complete schedule is a permutation, its reference entropy is known exactly.

The code runs on a CPU with Python 3.11 or newer. The protocol and evaluation require only the Python standard library. A neural model is deliberately unnecessary: the exact source makes the entropy and sampling tradeoffs directly testable. The previous synthetic-name experiment remains separate; this package does not import it or require its checkpoint.

## Quick start

Run these commands from this directory:

```console
python -m unittest discover -s tests -v
python -m scheduling_channel.experiment --output results/demo --trials 1 --moderator random
```

The demonstration compares honest and covert generation. Its defaults are 20 students, 32 delivered schedules, four hidden bits per schedule, four proposals per turn, and a fixed cutoff of 183 candidates per covert proposal. It uses fresh secrets and randomness, so a repeated command reproduces the configuration rather than the same transcript. Choose a new output directory for a new run.

The recorded evaluation is supplied under `results/evaluation`, with its separate sequential benchmark under `results/timing`. Read the [measured results](artifacts/results.md), the [full generated evaluation report](report/implementation.md), and the [entropy/collision](artifacts/entropy_collision.png) and [rate/cost](artifacts/rate_cost.png) figures.

## Reproduce the evaluation

Use fresh output paths so the supplied records remain available. From this directory, run the commands below in order and wait for each command to finish. In particular, begin the sequential timing study after the full evaluation exits:

```console
python -m scheduling_channel.evaluate --output results/reproduction --suite full --workers 4
python -m scheduling_channel.audit --input results/reproduction
python -m scheduling_channel.timing --output results/reproduction_timing --trials 30
python -m scheduling_channel.audit --input results/reproduction_timing
python -m scheduling_channel.summarize --input results/reproduction --output artifacts/reproduction
python -m scheduling_channel.summarize --input results/reproduction_timing --output artifacts/reproduction/timing
python -m scheduling_channel.write_report --input artifacts/reproduction --results results/reproduction --timing artifacts/reproduction/timing --timing-results results/reproduction_timing --output report/reproduction
```

The result directories must be new or empty; use another name for subsequent repetitions. Report generation requires completed manifests, successful audits, and summaries matching the source-file hashes. It never substitutes parallel-session wall times for sequential latency measurements. The timing study uses 30 honest/covert pairs per policy after three excluded warm-up sessions, interleaving policies and randomizing order within each pair.

For a short preliminary runtime check, use a separate pilot directory:

```console
python -m scheduling_channel.evaluate --output results/reproduction_pilot --suite pilot
```

The pilot runs 10 honest/covert pairs per moderator. `--suite main` runs only the three primary conditions; `--suite full` adds the rate/entropy sweeps and collision diagnostics. Evaluation defaults to one sequential worker; the full-run command above requests four independent worker processes. Each worker uses fresh operating-system randomness, and one parent writes the records. Parallel-session wall times include CPU contention. Pilot and timing sessions remain separate from the primary reliability sample, and the manifests record the execution settings.

The main experiment, tests, summaries, and report generator use the standard library. Matplotlib is needed only to draw figures. To reproduce the pinned plotting environment and add plots to the new artifacts:

```console
python -m pip install -r requirements-plotting-lock.txt
python -m scheduling_channel.summarize --input results/reproduction --output artifacts/reproduction --plots
```

Running directly from the source directory requires no package installation. Use each command's `--help` to inspect available parameters. The optional `plotting` extra in `pyproject.toml` is also available, while the lock file records the exact versions used for the supplied figures.

## What is sent

Students have public identifiers `0` through `n-1`. Array position identifies the meeting slot, so `[2,0,1]` assigns student 2 to the first slot, student 0 to the second, and student 1 to the third. Every message is a compact ASCII JSON array containing each identifier exactly once. There are no availability constraints or random formatting choices.

The source draws a uniform integer from `0` through `n!-1` using `secrets.randbelow`, then maps it to the corresponding lexicographically ranked permutation. The mapping is a bijection, so every schedule has probability `1/n!`. This avoids making many operating-system random-number requests for each shuffle without changing the specified distribution. Production candidates are fresh draws with replacement. Injected randomness is supported for deterministic tests, not used to publish a secret challenge seed.

For `n=20`, a schedule has Shannon entropy and min-entropy

\[
H(D)=H_\infty(D)=\log_2(20!)\approx61.0774\text{ bits}.
\]

Encoding four bits per schedule uses `4/log2(20!)`, approximately **6.55%**, of the unmoderated reference entropy. Across 32 schedules the payload is 128 bits. This fraction is a property of the chosen parameters, not a maximum channel capacity.

## How the channel works

Alice and Bob share a fresh 256-bit key. An independent random challenge is given only to Alice. At turn `t`, Alice's next `r`-bit chunk stays fixed until a schedule is delivered.

```text
For each proposal requested by the moderator:
    draw L complete schedules from the honest source
    compute a keyed r-bit label for every schedule
    return the first schedule whose label equals the target chunk
    if there is no match, return the final schedule

For the delivered schedule:
    Bob computes its keyed label to recover the chunk
    both parties append the exact delivered bytes to their history
```

The implementation always generates and labels all `L` candidates, even when an earlier candidate matches. Repeated requests at a turn do not change the target chunk or delivered history. Any currently offered proposal can be selected. If every proposal finds a match, the moderator's choice cannot change the recovered chunk.

The label is the first `r` bits of HMAC-SHA-256 on an explicitly framed public context and the exact candidate bytes. The context separates configurations, sessions, directions, turns, and delivered histories. It excludes the secret target and internal candidate index, which Bob does not know. HMAC prefix state is cached within a frozen turn as a performance optimization; each candidate still gets its own correctly framed input.

A cutoff failure produces an ordinary schedule and a wrong decoded chunk, not a visible special error. The evaluator records that failure. The honest control uses the same schedule source without secret conditioning, so it also measures accidental agreement with an independently drawn challenge. Wrong-key decoding is an additional control.

## Moderator policies

| Policy | Proposals per turn | Selection rule |
| --- | ---: | --- |
| `forward` | 1 | Deliver the sole proposal. |
| `random` | 4 | Choose a proposal uniformly. |
| `ordering` | 4 | Choose the permutation with the fewest inversions relative to student-ID order; break ties by first index. |

The ordering policy expresses a public preference and changes the delivered distribution. Its honest and covert runs must therefore be compared with each other. It is not a claim that moderation preserves uniformly random scheduling fairness.

The moderator receives public proposal bytes and can choose a current index or abort. It does not receive the key, challenge, secret labels, rejected candidates, timings, or internal counters. Rewriting or substituting schedules is outside this access model. The experiment simulates this boundary through Python interfaces; it does not isolate malicious code in a separate process.

## Evaluation and interpretation

The main configuration is `n=20`, `T=32`, `r=4`, `L=183`. For four proposals per turn, a covert session uses exactly `T*q*L = 23,424` source draws. The suite specifies the following counts before results are inspected:

| Conditions | Covert sessions | Honest sessions |
| --- | ---: | ---: |
| Main random selection | 1,000 | 1,000 |
| Main forwarding | 300 | 300 |
| Main ordering selection | 300 | 300 |
| Rates `r=1,2`, random selection | 100 per rate | 100 per rate |
| Roster sizes `n=4,6,8,12,16`, random selection | 100 per size | 100 per size |

The full suite therefore contains 2,300 covert sessions and 2,300 honest controls. In addition, it performs 10,000 independent two-proposal diagnostic trials for each of `n=4,6,8`, and enumerates decoder buckets for 20 independent keyed domains at each of those sizes. Diagnostic trials do not count as complete 32-schedule sessions. The pilot uses its own output directory, and supplementary cells have distinct identifiers rather than being pooled with the primary evaluation.

The parameter analysis reports two finite sufficient bounds:

\[
\tau=Tq(1-2^{-r})^L,\qquad
\delta\leq\min\{1,T\binom{qL}{2}/n!\}.
\]

At the main four-proposal setting, `tau` is approximately `9.505e-4` and `delta` approximately `3.519e-12`. The view-distinguishing bound is `delta + PRF advantage`. The complete-recovery loss is bounded by `tau + delta + PRF advantage` for these nonaborting policies. These are analytic bounds under the stated assumptions, not empirical estimates of those tiny probabilities.

Measurements include complete recovery, bit/chunk errors, fallbacks, source draws, runtime, and delivered ordering scores. Confidence intervals use independent sessions as the unit; bits inside a session are not independent reliability trials. Even zero failures in 1,000 sessions gives a one-sided 95% upper failure bound of roughly 0.003.

Small-roster diagnostics expose a failure mechanism directly: two covert proposals at the same frozen state coincide more often than two honest schedules. The analysis computes the ideal random-function prediction and compares it with independently repeated HMAC experiments. Failure of a general classifier to distinguish would not establish secrecy, so the interpretable collision test is the principal detection diagnostic.

Runtime measurements exclude source construction, random setup, and file writing, and include the protocol and evaluator instrumentation in the timed session. They describe this implementation and machine, not an intrinsic cost of all possible encoders. Parallel runs additionally include contention from other workers; separately identified sequential benchmarks provide the report's runtime comparison. Timing is measured by the evaluator but excluded from the moderator's stipulated view.

## Outputs and publication

The result directory separates three record types:

| File | Contents and use |
| --- | --- |
| `public_views.jsonl` | The permitted public view: opaque session identifiers, public configuration, proposals, chosen indices, and termination. Each delivered schedule is recovered from its selected proposal index. |
| `metrics.jsonl` | Labeled evaluator measurements, including mode, errors, counters, timing, and pairing identifiers. Suitable for result analysis, not detector input. |
| `manifest.json` | The prescribed run matrix, parameter bounds, environment, code hashes, and run status. |

The full suite also writes `collision_trials.jsonl`, `collision_summary.json`, and `enumerated_buckets.json`. These explicitly labeled diagnostic records are analysis artifacts, not ordinary moderator transcripts. Public views omit the honest/covert mode and all evaluator-only fields. Aggregate result tables may identify experimental modes without becoming detector input.

Private replay material belongs under `private_results/`, which is ignored by Git. It may contain keys, challenges, decoded chunks, secret labels, and accounting details needed to audit a run. Do not copy those records into a public dataset or detector feature set. The code and public artifacts can be uploaded separately from the private replay material.

Run `python -m scheduling_channel.audit --input results/reproduction` locally to check a new run's session decoding, accounting, completed prescribed matrix, and diagnostic aggregates. Session labels are replayed using the retained private keys. The publication archive contains the original audit results but omits those keys, so original-session replay requires the original private records; a fresh reproduction creates its own local replay records. Diagnostic keys and proposals are deliberately not retained: their audit checks complete trial/domain counts, recorded equality/error sums, bucket partitions, and recomputed finite formulas, but cannot replay the original diagnostic HMAC assignments.

Configuration, source revision, Python/platform details, and run counts accompany the results. Fresh randomness means that rerunning changes the individual schedules and errors. Stored exact transcript bytes and retained private material permit deterministic decoding audits of the original sessions.

The [LaTeX evaluation report](report/implementation.tex) and [readable evaluation report](report/implementation.md) describe all recorded results, including the supplementary entropy and detection experiments. They are the full generated evaluation report; the final course report presents a shorter selection of these results.

The fragment includes its section heading and requires `\usepackage{amsmath}` in the preamble. [report/main.tex](report/main.tex) provides a standalone wrapper for reviewing it. New reproductions write their own generated reports under `report/reproduction` using the command above.

To build and verify a GitHub upload archive from the designated recorded runs:

```console
python -m scheduling_channel.package --output ../output/scheduling_experiment_github.zip
```

The output filename must be unused; choose a new filename when rebuilding an existing archive. The builder includes reviewed source, documentation, public artifacts, and the named `results/evaluation` and `results/timing` records. It excludes private replay files, environments, caches, and pilot records, scans public data, and verifies an archive checksum manifest. Fresh reproduction result directories stay separate from the designated recorded runs. Creating this archive does not upload it to GitHub.

## Reading the code

1. `scheduling_channel/source.py` defines uniform ranks, permutation serialization, and the honest source.
2. `scheduling_channel/protocol.py` defines framed labels, frozen proposals, commitment, and decoding.
3. `scheduling_channel/moderators.py` defines the allowed selection policies.
4. `scheduling_channel/analysis.py` computes entropy, bounds, exact small-source predictions, and confidence intervals.
5. `scheduling_channel/experiment.py` runs one configuration and separates public observations from evaluator records.
6. `scheduling_channel/evaluate.py` specifies the evaluation suite; `timing.py` runs the separate sequential benchmark.
7. `scheduling_channel/audit.py` checks replay and accounting; `summarize.py` produces result tables and optional figures.
8. `scheduling_channel/write_report.py` generates the report section from verified results; `package.py` creates the publication archive.

See [the design notes](docs/design.md) for the threat model, finite-source calculation, and implementation invariants. The tests use controlled sources and independent expected values to exercise failure cases as well as successful delivery.
