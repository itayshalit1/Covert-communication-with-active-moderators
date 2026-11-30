# Implementation and evaluation

We implemented the shared-secret sampling construction using a controlled scheduling task. The experiment measures recovery, computational cost, and the fraction of a precisely known reference entropy used for communication. The sender assigns students to a teacher's ordered meeting slots; every student appears exactly once. The source is algorithmic and requires no neural model or training.

## Experimental setup

For n students, the honest source draws a uniform integer in [0,n!) using operating-system-backed bounded-integer rejection and converts it to a lexicographically ranked permutation. This bijection makes all n! schedules equiprobable. Each schedule has one compact ASCII JSON encoding, with array positions identifying public meeting slots. Candidates are independent draws with replacement. The main setting uses n=20 and T=32 independent scheduling instances.

\[
\begin{aligned}
H(D_t)=H_\infty(D_t)&=\log_2(20!)\approx61.0774,\\
\rho&=\frac{4}{\log_2(20!)}\approx0.06549.
\end{aligned}
\]

Each session carries 128 independently uniform hidden bits, four per schedule; the nominal utilization is 6.55%. Its denominator is the unmoderated reference entropy. Alice and Bob share a fresh 256-bit key, and Alice receives an independent challenge after setup. HMAC-SHA-256 assigns four-bit labels to exact candidate bytes and framed session, configuration, direction, turn, and delivered-history fields.

For every proposal, Alice generates and labels all L=183 candidates, returning the first matching schedule or the final candidate if none matches. A fallback is a failed proposal; it causes a decoding error only if selected for delivery. Probes leave the target and history frozen; only delivery advances them. Bob decodes the selected schedule using the shared key and public history. Forwarding requests one proposal; random selection chooses uniformly among four; ordering selection chooses the schedule with the fewest out-of-order student pairs among four proposals, breaking ties by index. Ordering is an intentional public preference, so its covert and honest outputs are compared under the same selection policy.

The primary evaluation contains 1,600 covert sessions and 1,600 honest controls: 300 per arm for forward, 1000 per arm for random, 300 per arm for ordering. An additional 700 covert sessions and matching controls cover lower payload rates and smaller rosters. Keys, challenges, source draws, and moderator randomness are fresh across sessions. Honest generation ignores its evaluation challenge, and a separate wrong-key receiver supplies a diagnostic control. Pilot and timing sessions are excluded from these reliability counts.

## Recovery and cost

The primary covert runs recovered 1,599/1,600 complete payloads, with 1 incorrect delivered chunk and 2 errors among 204,800 delivered bits (BER 0.0010%). They completed 1,600 sessions and recorded 3 fallbacks among 176,000 proposals. The table separates complete recovery from proposal failures, including proposals that were not delivered.

| Moderator | q | Recovered | Bit errors | Fallbacks | Median (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Forward | 1 | 300/300 | 0 | 0 | 0.1929 |
| Random | 4 | 999/1000 | 2 | 2 | 0.7835 |
| Ordering | 4 | 300/300 | 0 | 1 | 0.7998 |

Primary covert scheduling results. Bit errors count delivered payload bits; fallbacks count all offered proposals. Median times come from a separate sequential benchmark, not the concurrent evaluation.

Honest controls recovered 0/1,600 full challenges and had 50.20% bit accuracy. Wrong-key decoding of covert sessions had 49.97% bit accuracy and 0 full recoveries. For random selection, 999/1000 sessions recovered completely; its one-sided 95% Clopper-Pearson upper bound on session failure is 0.473%. Sessions, rather than their correlated bits, are the independent trials for this interval.

The evaluation used Python 3.12.14 on a CPU with 4 worker processes. We measured latency separately using 30 independent honest/covert pairs per policy, executed sequentially. The table reports median covert-session times from that benchmark. Timers include sampling, selection, decoding, and evaluator instrumentation, but exclude initialization and file output. Concurrent evaluation times include CPU contention. Fixed work requires 5,856 source draws per forwarding session and 23,424 per four-proposal session. The 6.55% nominal density excludes the entropy and work of discarded candidates; counting all draws gives the nominal sampling efficiency r/(qL)=4/(4*183)=0.00546 payload bits per generated schedule.

## Entropy and collision diagnostics

The lower-rate sweep gave r=1: 100/100 recovered, 1.64% utilization, 2,176 draws/session; r=2: 100/100 recovered, 3.27% utilization, 5,248 draws/session. The smaller-roster sweep retained r=4 and L=183; complete recovery was n=4: 0/100, n=6: 100/100, n=8: 100/100, n=12: 100/100, n=16: 100/100. Increasing payload width raises nominal utilization but increases rejection-sampling cost, while decreasing roster size increases repeated candidates and can leave some target values without any matching schedule.

We separately requested two proposals at a frozen state with a fresh key and target per trial. For n=4, 5,367/10,000 covert pairs and 399/10,000 honest pairs were identical; the ideal probabilities are 0.535343 and 0.0416667. For n=6, 244/10,000 covert pairs and 16/10,000 honest pairs were identical; the ideal probabilities are 0.0227047 and 0.00138889. For n=8, 3/10,000 covert pairs and 1/10,000 honest pairs were identical; the ideal probabilities are 0.000396967 and 2.48016e-05. At n=8, the ideal collision events are rare, so these finite trial counts provide limited precision; zero or few observed collisions would not certify absence of a channel.

## Interpretation and limitations

For the main four-proposal configuration, the sufficient cutoff term is 0.000950503 and the collision term is 3.51904e-12. The theoretical recovery loss includes both terms and the PRF advantage; the covertness bound includes the collision and PRF terms. These calculations are distinct from measured reliability. The implementation and replay audit establish operation and record consistency, while the small-source diagnostic illustrates a concrete detection mechanism. In particular, the six-student condition shows why successful recovery alone does not establish covertness. They do not empirically prove computational indistinguishability. The moderator can select only unchanged current proposals; rewriting, replacement, timing observations, and hostile process-memory access are outside the evaluated model.

<!-- Generated from audited evaluation run af98363549c086d0d1705fe554b0308f. Sequential timing run: 02cc7f44b0fe7d1c265e197fb051bd44. -->
