# Design and analysis notes

## Reference task and randomness

A legitimate response assigns `n` distinct students to `n` ordered slots. The full array is sent, and no student appears twice. A session comprises `T` independent scheduling instances. The honest source is fixed before the covert key and payload are generated.

There are exactly `M=n!` possible schedules. A uniform rank in `[0,M)` followed by lexicographic unranking yields a uniform permutation because the correspondence is one-to-one. Canonical JSON encoding preserves that correspondence between permutations and transmitted messages. Consequently both Shannon entropy and min-entropy equal `log2(M)`. Over independent reference responses the transcript entropy is `T log2(M)`.

`secrets.randbelow` supplies production rank randomness. No public pseudorandom seed controls keys, challenges, or cover draws. Tests may inject a deterministic bounded-integer function so they can check exhaustive small examples. Such tests establish the mapping and protocol behavior; the mathematical bijection, rather than a sample-frequency test, establishes the specified uniform distribution.

MicroGPT is not used in this experiment. Model-generated spelling or formatting would introduce additional distributional questions without helping the controlled entropy measurement. The prior name-generation implementation is preserved separately.

## Parties, queries, and state

Alice and Bob initially share a uniformly random 256-bit key. A fresh uniform payload is sampled independently and given to Alice. Bob's initial information contains no payload or payload-generation seed.

The public state consists of the configuration, session identifier, direction, turn index, and all previously delivered message bytes. Each proposal query runs at a frozen state. It uses fresh cover randomness but the same key, target chunk, and public context. Rejected candidates do not become history. Only a selected current proposal advances the turn; an abort ends the session.

The moderator can inspect every proposed schedule and choose a current proposal unchanged. Reference-source descriptions and protocol algorithms are public. Hidden keys, payloads, internal candidates, PRF values, timings, and work counters are absent from the moderator interface. The software simulates this access model in one process, rather than defending against arbitrary code that reads process memory.

The comparison is with the same moderator querying an honest sender. For example, selecting the least-inverted permutation from four honest draws already biases the delivered distribution. Comparing a moderated covert transcript with an unmoderated uniform transcript would test the wrong experiment.

## Keyed labels and fixed-work sampling

The label function takes the first `r` bits of HMAC-SHA-256 on framed context and candidate fields. Including the session, direction, turn, delivered history, and configuration prevents unintended reuse of one label domain in another context. The exact wire format is implemented and tested in `protocol.py`. Strings are converted to bytes unambiguously; candidates are not normalized after labeling.

A label does not include the target, proposal index, or internal draw index. Bob knows the shared key and delivered public context, but not Alice's target or the hidden sampling path. Identical candidates at the same frozen state must have identical labels, including across separate proposal calls.

For each proposal, generate `L` independent complete schedules and compute every label. Return the first candidate with the desired label, or the final candidate if no match occurs. The final fallback is a normal source sample. It has the wrong label by construction when all candidates failed.

Caching an HMAC state after the public prefix changes computation, not message probabilities. Each candidate label is computed from a copy of that state with its individually framed candidate field appended. The cache is replaced when public state advances.

The implementation's fixed work intentionally counts all `L` candidate draws and PRF evaluations, including candidates after the first match. Thus a complete covert session has exactly `TqL` draws when every turn uses `q` proposals. Early stopping would preserve the selected-message law, but it is not the fixed-work configuration measured here.

## Finite sufficient bounds and utilization

Let `Q=Tq` be the maximum number of moderator proposal queries. In the fresh-label proof hybrid, a proposal lacks a matching label with probability `(1-2^-r)^L`. A union bound gives

\[
\tau=Q(1-2^{-r})^L.
\]

In the consistent random-function hybrid, a repeated candidate at the same turn and history reuses its label. The probability of any such internal collision is at most

\[
\delta\leq T\binom{qL}{2}/M.
\]

Round separation permits the per-turn bound. It would not follow merely from a total query count without a per-turn cap. Values above one are vacuous and are displayed as one.

The fresh-label hybrid has exactly the honest moderator view because the index chosen from candidates depends on independent labels rather than candidate content. Transferring back through the collision and PRF hybrids gives view advantage at most `delta + PRF advantage`. Recovery additionally requires successful matching, so its loss includes `tau`. Adding the cutoff term to the view bound would conflate these arguments.

The nominal utilization is `r/log2(M)`. It uses the entropy of the unmoderated reference source. It does not claim the same denominator after selection, and it does not measure computational efficiency. The latter can be expressed separately as `r/(qL)` delivered payload bits per source draw.

The cutoff needed for a specified ideal failure budget `epsilon_f` is

\[
L=\left\lceil\frac{\ln(Q/\epsilon_f)}{-\ln(1-2^{-r})}\right\rceil.
\]

These are sufficient finite parameters, not exact optimal capacity. Raising `r` increases utilization but requires approximately `2^r` candidates per match. The cryptographic PRF assumption is additional to the finite probabilistic calculation.

## Exact two-proposal calculation for small sources

Fix one frozen state and one target label. For a particular decoder let `s` be the number of schedules with that label, `p=s/M`, and `a=(1-p)^L`. The proposal has total probability `1-a` on the matching bucket and `a` on its complement; symmetry makes it uniform within either set.

The exact proposal error is `a`. For `0<s<M`, two independently sampled proposals at this same frozen state coincide with probability

\[
C(s)=\frac{(1-a)^2}{s}+\frac{a^2}{M-s}.
\]

At `s=0` or `s=M`, the proposal is uniform on all `M` messages and `C(s)=1/M`; the respective errors are one and zero.

With an ideal random function assigning independent `r`-bit labels, `S` is binomial with parameters `M` and `2^-r`. Summing `a(S)` and `C(S)` over that distribution gives exact finite expressions for the mean error and collision probability. The implementation evaluates these expressions numerically using stable weights and reports their floating-point values. It does not enumerate all possible random functions.

Honest proposals coincide with probability `1/M`. In the random-function experiment averaged over the hidden function, symmetry gives equal mass to every diagonal ordered pair and to every off-diagonal ordered pair. Therefore the absolute collision-probability difference is exactly the total variation distance for this two-proposal view. This statement is not about a fixed known key or a complete adaptive multi-round transcript. HMAC measurements are compared with the ideal prediction under the stated PRF assumption.

The general lower bound, averaging over independent uniform targets and keys, is

\[
\operatorname{Adv}_{\rm equality}\geq
\max\{0,[2^r(1-\eta)^2-1]/M\},
\]

where `eta` is average proposal decoding error. This makes the necessary entropy margin visible. A vacuous sufficient upper bound alone does not demonstrate an attack; actual collision measurements or this lower bound provide the relevant evidence.

## Evaluation records and statistical units

Each independent session receives fresh private randomness. The evaluator keeps complete recovery, errors, fallbacks, actual source/PRF counts, selections, and timing. Public transcript records retain only permitted moderator observations. Mode labels, pairing information, decoded data, and resource counters belong to evaluator records or explicitly identified analysis summaries. Private replay keys are excluded from publication.

Honest controls generate the same legitimate task without using the challenge. For a nonaborting honest session, exact recovery of an independent `Tr`-bit challenge has probability `2^-Tr`, even if the decoded labels themselves are correlated. With aborts, joint completion and recovery has probability `alpha_E 2^-Tr` under this honest experiment.

Complete-recovery confidence intervals use sessions as independent trials. Bit and chunk error rates are descriptive summaries; treating all bits from one session as independent would overstate the evidence. A failed or aborted session stays in the denominator. A small empirical evaluation cannot verify the tiny cryptographic bounds.

The main runtime covers generation, selection, decoding, and evaluator instrumentation. File output, source construction, and random setup are outside the timed interval. Evaluation defaults to one sequential worker; `--workers 4` distributes independent session pairs across four processes and retains a single parent writer. Each worker draws fresh operating-system randomness rather than inheriting a public deterministic seed. Per-session wall times in parallel runs include CPU contention, so report interpretable performance from a separately identified sequential benchmark. Do not merge that timing sample into the main reliability sample without explicitly changing the stated analysis. Timing is an evaluator measurement and is not part of the claimed moderator-visible security guarantee.

The audit verifies that the manifest is complete, the prescribed session matrix is present once per mode and trial, and public/private/metric records align. It replays all session proposal labels and decoding, recomputes the delivered inversion scores, and checks accounting. For the full suite it also reconciles diagnostic trial events with their summaries, requires all 20 enumerated domains per roster size, checks that each 16-bucket vector partitions all `n!` messages, and recomputes conditional and ideal finite formulas. Diagnostic keys and proposal text are not retained; these checks establish record consistency rather than independently replaying those diagnostic HMAC assignments.

## Invariants worth checking

The test suite should make failures explicit: missing/duplicate students; ambiguous serialization; incorrect multi-bit extraction; inconsistent label framing; stale public history; hidden advancement during a probe; commitment of an unoffered message; first-match or fallback errors; wrong accounting after a match; and accidental use of private inputs in honest generation.

Correctness tests use small, controlled candidate streams as well as end-to-end sessions. Statistical diagnostics complement these tests. Neither a passing test suite nor zero observed decoding errors is a proof of computational indistinguishability.
