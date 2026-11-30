# Scheduling experiment measured results

Run status: **complete**. The records contain 180 sessions.

This file is generated from saved session metrics. The intervals below use independent sessions; bits and rounds within a session are not treated as independent trials. Any aborted session remains a failure in complete-payload recovery.

## Session recovery and timing

| Cell | Mode | n | Bits/schedule | q | Recovered/session count | Recovery 95% CI | Bit errors/delivered | Mean seconds | Median seconds | p95 seconds |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| timing_forward | covert | 20 | 4 | 1 | 30/30 | [0.88430, 1.00000] | 0/3840 | 0.2226 | 0.1929 | 0.3573 |
| timing_forward | honest | 20 | 4 | 1 | 0/30 | [0.00000, 0.11570] | 1947/3840 | 0.0119 | 0.0095 | 0.0205 |
| timing_ordering | covert | 20 | 4 | 4 | 30/30 | [0.88430, 1.00000] | 0/3840 | 0.8815 | 0.7998 | 1.4959 |
| timing_ordering | honest | 20 | 4 | 4 | 0/30 | [0.00000, 0.11570] | 1908/3840 | 0.0283 | 0.0276 | 0.0412 |
| timing_random | covert | 20 | 4 | 4 | 30/30 | [0.88430, 1.00000] | 0/3840 | 0.8626 | 0.7835 | 1.3989 |
| timing_random | honest | 20 | 4 | 4 | 0/30 | [0.00000, 0.11570] | 1891/3840 | 0.0140 | 0.0120 | 0.0216 |

Recorded timing definition: sequential; excludes initialization and writing; includes evaluator instrumentation

Sessions were measured sequentially with one worker on the recorded machine. These are not hardware-independent throughput measurements. The p95 uses linear interpolation between sorted session observations.

## Work, failures, and controls

| Cell | Mode | Complete | Draws/session | Fallbacks/proposals | Wrong-key bit accuracy | Wrong-key full recoveries | Mean inversions | 95% upper session failure |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| timing_forward | covert | 30/30 | 5,856 | 0/960 | 0.49062 | 0 | 95.108 | 0.09503 |
| timing_forward | honest | 30/30 | 32 | 0/960 | 0.49714 | 0 | 95.263 | 1.00000 |
| timing_ordering | covert | 30/30 | 23,424 | 0/3840 | 0.49089 | 0 | 79.692 | 0.09503 |
| timing_ordering | honest | 30/30 | 128 | 0/3840 | 0.50755 | 0 | 79.607 | 1.00000 |
| timing_random | covert | 30/30 | 23,424 | 0/3840 | 0.51094 | 0 | 94.751 | 0.09503 |
| timing_random | honest | 30/30 | 128 | 0/3840 | 0.50495 | 0 | 95.709 | 1.00000 |

Wrong-key results are diagnostics. Honest output ignores the challenge and is not expected to recover it. The ordering moderator prefers fewer inversions, so its delivered distribution is deliberately biased; its honest and covert runs must be compared under the same policy. Fallback frequencies and bit-error fractions are descriptive because events within a session can be correlated.

## Analytic quantities distinct from measurements

A uniform permutation has Shannon and min-entropy log2(n!), conditional on the fixed public roster and slot order. Nominal utilization is r/log2(n!), measured against the unmoderated reference source. The sufficient bounds are tau=Tq(1-2^-r)^L and delta=min(1,T choose(qL,2)/n!). Add the unquantified PRF advantage to the covertness bound delta and the recovery-loss bound tau+delta. These are analytic statements, not observed detection or failure probabilities.

| Cell | Entropy/schedule | Nominal utilization | Cutoff L | Cutoff bound tau | Collision bound delta |
| --- | ---: | ---: | ---: | ---: | ---: |
| timing_forward | 61.077384 | 6.549% | 183 | 0.000237626 | 2.19037e-13 |
| timing_ordering | 61.077384 | 6.549% | 183 | 0.000950503 | 3.51904e-12 |
| timing_random | 61.077384 | 6.549% | 183 | 0.000950503 | 3.51904e-12 |

A collision bound equal to one is vacuous and does not, by itself, prove insecurity. The low-entropy collision diagnostic below measures an explicit distinguishing test. The separate parameter table includes analytic r=6 and r=8 configurations even if they were not run.

## Independent frozen-state collision trials

No collision-summary file was present for this run.

## Scope

The moderator observes proposals and selections, but not keys, targets, rejected internal candidates, timing, or work counters. This is an interface simulation, not process isolation against malicious code. Recovery measurements do not prove computational indistinguishability or payload secrecy. Exact source entropy comes from the uniform algorithmic sampler; no neural-model entropy is claimed.

Recorded environment: Python 3.12.14; Windows-11-10.0.26200-SP0; Intel64 Family 6 Model 140 Stepping 1, GenuineIntel.

Input-file SHA-256 hashes and complete numeric aggregates are retained in summary.json.
