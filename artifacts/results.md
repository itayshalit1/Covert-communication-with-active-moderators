# Scheduling experiment measured results

Run status: **complete**. The records contain 4,600 sessions.

This file is generated from saved session metrics. The intervals below use independent sessions; bits and rounds within a session are not treated as independent trials. Any aborted session remains a failure in complete-payload recovery.

## Session recovery and timing

| Cell | Mode | n | Bits/schedule | q | Recovered/session count | Recovery 95% CI | Bit errors/delivered | Mean seconds | Median seconds | p95 seconds |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| entropy_n12 | covert | 12 | 4 | 4 | 100/100 | [0.96378, 1.00000] | 0/12800 | 1.8697 | 1.7996 | 2.3536 |
| entropy_n12 | honest | 12 | 4 | 4 | 0/100 | [0.00000, 0.03622] | 6438/12800 | 0.0342 | 0.0301 | 0.0694 |
| entropy_n16 | covert | 16 | 4 | 4 | 100/100 | [0.96378, 1.00000] | 0/12800 | 2.1506 | 2.0938 | 2.6084 |
| entropy_n16 | honest | 16 | 4 | 4 | 0/100 | [0.00000, 0.03622] | 6459/12800 | 0.0352 | 0.0328 | 0.0499 |
| entropy_n4 | covert | 4 | 4 | 4 | 0/100 | [0.00000, 0.03622] | 1384/12800 | 1.7178 | 1.3411 | 3.3011 |
| entropy_n4 | honest | 4 | 4 | 4 | 0/100 | [0.00000, 0.03622] | 6418/12800 | 0.0555 | 0.0262 | 0.1927 |
| entropy_n6 | covert | 6 | 4 | 4 | 100/100 | [0.96378, 1.00000] | 0/12800 | 1.3118 | 1.2542 | 1.6341 |
| entropy_n6 | honest | 6 | 4 | 4 | 0/100 | [0.00000, 0.03622] | 6420/12800 | 0.0302 | 0.0261 | 0.0502 |
| entropy_n8 | covert | 8 | 4 | 4 | 100/100 | [0.96378, 1.00000] | 0/12800 | 1.2789 | 1.2275 | 1.5883 |
| entropy_n8 | honest | 8 | 4 | 4 | 0/100 | [0.00000, 0.03622] | 6333/12800 | 0.0284 | 0.0260 | 0.0422 |
| main_forward | covert | 20 | 4 | 1 | 300/300 | [0.98778, 1.00000] | 0/38400 | 1.5425 | 1.0270 | 4.8192 |
| main_forward | honest | 20 | 4 | 1 | 0/300 | [0.00000, 0.01222] | 19180/38400 | 0.1330 | 0.0456 | 0.3527 |
| main_ordering | covert | 20 | 4 | 4 | 300/300 | [0.98778, 1.00000] | 0/38400 | 4.3663 | 4.2450 | 6.3845 |
| main_ordering | honest | 20 | 4 | 4 | 0/300 | [0.00000, 0.01222] | 19105/38400 | 0.1661 | 0.1324 | 0.3514 |
| main_random | covert | 20 | 4 | 4 | 999/1000 | [0.99444, 0.99997] | 2/128000 | 3.4528 | 3.0902 | 5.9084 |
| main_random | honest | 20 | 4 | 4 | 0/1000 | [0.00000, 0.00368] | 63715/128000 | 0.0776 | 0.0525 | 0.1758 |
| rate_r1 | covert | 20 | 1 | 4 | 100/100 | [0.96378, 1.00000] | 0/3200 | 0.5813 | 0.4829 | 1.1822 |
| rate_r1 | honest | 20 | 1 | 4 | 0/100 | [0.00000, 0.03622] | 1586/3200 | 0.1398 | 0.0847 | 0.4187 |
| rate_r2 | covert | 20 | 2 | 4 | 100/100 | [0.96378, 1.00000] | 0/6400 | 1.1828 | 1.1002 | 2.0037 |
| rate_r2 | honest | 20 | 2 | 4 | 0/100 | [0.00000, 0.03622] | 3207/6400 | 0.1182 | 0.0762 | 0.3267 |

Recorded timing definition: 4 concurrent independent worker processes; per-session wall time includes CPU contention; excludes initialization and writing; includes evaluator instrumentation

The run used 4 workers concurrently. Per-session elapsed times therefore include competition for shared CPU resources and are not isolated single-worker latency measurements. These are not hardware-independent throughput measurements. The p95 uses linear interpolation between sorted session observations.

## Work, failures, and controls

| Cell | Mode | Complete | Draws/session | Fallbacks/proposals | Wrong-key bit accuracy | Wrong-key full recoveries | Mean inversions | 95% upper session failure |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| entropy_n12 | covert | 100/100 | 23,424 | 0/12800 | 0.50922 | 0 | 32.742 | 0.02951 |
| entropy_n12 | honest | 100/100 | 128 | 0/12800 | 0.49938 | 0 | 33.039 | 1.00000 |
| entropy_n16 | covert | 100/100 | 23,424 | 0/12800 | 0.50672 | 0 | 60.000 | 0.02951 |
| entropy_n16 | honest | 100/100 | 128 | 0/12800 | 0.49906 | 0 | 59.603 | 1.00000 |
| entropy_n4 | covert | 100/100 | 23,424 | 2572/12800 | 0.49766 | 0 | 3.009 | 1.00000 |
| entropy_n4 | honest | 100/100 | 128 | 0/12800 | 0.49750 | 0 | 3.020 | 1.00000 |
| entropy_n6 | covert | 100/100 | 23,424 | 0/12800 | 0.50258 | 0 | 7.476 | 0.02951 |
| entropy_n6 | honest | 100/100 | 128 | 0/12800 | 0.50328 | 0 | 7.401 | 1.00000 |
| entropy_n8 | covert | 100/100 | 23,424 | 0/12800 | 0.49617 | 0 | 13.957 | 0.02951 |
| entropy_n8 | honest | 100/100 | 128 | 0/12800 | 0.49898 | 0 | 13.908 | 1.00000 |
| main_forward | covert | 300/300 | 5,856 | 0/9600 | 0.49656 | 0 | 94.970 | 0.00994 |
| main_forward | honest | 300/300 | 32 | 0/9600 | 0.49953 | 0 | 94.698 | 1.00000 |
| main_ordering | covert | 300/300 | 23,424 | 1/38400 | 0.50018 | 0 | 79.105 | 0.00994 |
| main_ordering | honest | 300/300 | 128 | 0/38400 | 0.50534 | 0 | 79.197 | 1.00000 |
| main_random | covert | 1000/1000 | 23,424 | 2/128000 | 0.50042 | 0 | 94.977 | 0.00473 |
| main_random | honest | 1000/1000 | 128 | 0/128000 | 0.49933 | 0 | 94.892 | 1.00000 |
| rate_r1 | covert | 100/100 | 2,176 | 0/12800 | 0.50438 | 0 | 95.338 | 0.02951 |
| rate_r1 | honest | 100/100 | 128 | 0/12800 | 0.50594 | 0 | 94.793 | 1.00000 |
| rate_r2 | covert | 100/100 | 5,248 | 0/12800 | 0.49953 | 0 | 94.669 | 0.02951 |
| rate_r2 | honest | 100/100 | 128 | 0/12800 | 0.50125 | 0 | 94.902 | 1.00000 |

Wrong-key results are diagnostics. Honest output ignores the challenge and is not expected to recover it. The ordering moderator prefers fewer inversions, so its delivered distribution is deliberately biased; its honest and covert runs must be compared under the same policy. Fallback frequencies and bit-error fractions are descriptive because events within a session can be correlated.

## Analytic quantities distinct from measurements

A uniform permutation has Shannon and min-entropy log2(n!), conditional on the fixed public roster and slot order. Nominal utilization is r/log2(n!), measured against the unmoderated reference source. The sufficient bounds are tau=Tq(1-2^-r)^L and delta=min(1,T choose(qL,2)/n!). Add the unquantified PRF advantage to the covertness bound delta and the recovery-loss bound tau+delta. These are analytic statements, not observed detection or failure probabilities.

| Cell | Entropy/schedule | Nominal utilization | Cutoff L | Cutoff bound tau | Collision bound delta |
| --- | ---: | ---: | ---: | ---: | ---: |
| entropy_n12 | 28.835455 | 13.872% | 183 | 0.000950503 | 0.0178736 |
| entropy_n16 | 44.250140 | 9.040% | 183 | 0.000950503 | 4.09194e-07 |
| entropy_n4 | 4.584963 | 87.242% | 183 | 0.000950503 | 1 |
| entropy_n6 | 9.491853 | 42.141% | 183 | 0.000950503 | 1 |
| entropy_n8 | 15.299208 | 26.145% | 183 | 0.000950503 | 1 |
| main_forward | 61.077384 | 6.549% | 183 | 0.000237626 | 2.19037e-13 |
| main_ordering | 61.077384 | 6.549% | 183 | 0.000950503 | 3.51904e-12 |
| main_random | 61.077384 | 6.549% | 183 | 0.000950503 | 3.51904e-12 |
| rate_r1 | 61.077384 | 1.637% | 17 | 0.000976563 | 2.99626e-14 |
| rate_r2 | 61.077384 | 3.275% | 41 | 0.000965432 | 1.75803e-13 |

A collision bound equal to one is vacuous and does not, by itself, prove insecurity. The low-entropy collision diagnostic below measures an explicit distinguishing test. The separate parameter table includes analytic r=6 and r=8 configurations even if they were not run.

## Independent frozen-state collision trials

| n | Mode | Collisions/trials | Observed probability | 95% CI | Ideal prediction |
| ---: | --- | ---: | ---: | --- | ---: |
| 4 | honest | 399/10000 | 0.039900 | [0.036148, 0.043922] | 0.041667 |
| 4 | covert | 5367/10000 | 0.536700 | [0.526867, 0.546511] | 0.535343 |
| 6 | honest | 16/10000 | 0.001600 | [0.000915, 0.002597] | 0.001389 |
| 6 | covert | 244/10000 | 0.024400 | [0.021465, 0.027616] | 0.022705 |
| 8 | honest | 1/10000 | 0.000100 | [0.000003, 0.000557] | 0.000025 |
| 8 | covert | 3/10000 | 0.000300 | [0.000062, 0.000876] | 0.000397 |

Each trial samples a fresh key and target, then compares two proposals generated at the same frozen state. Intervals are separate Clopper–Pearson intervals for the honest and covert equality probabilities. The ideal predictions average exact bucket expressions over a hidden random function; HMAC is the implemented PRF. Agreement is an empirical comparison, not an identity between HMAC and a random function.

| n | Observed covert proposal-error fraction | Ideal mean proposal error |
| ---: | ---: | ---: |
| 4 | 0.2129500 | 0.2126173 |
| 6 | 0.0000000 | 0.0000303 |
| 8 | 0.0000000 | 0.0000076 |

The two proposal errors within a pair are dependent; no confidence interval based on 2N independent errors is asserted.

## Scope

The moderator observes proposals and selections, but not keys, targets, rejected internal candidates, timing, or work counters. This is an interface simulation, not process isolation against malicious code. Recovery measurements do not prove computational indistinguishability or payload secrecy. Exact source entropy comes from the uniform algorithmic sampler; no neural-model entropy is claimed.

Recorded environment: Python 3.12.14; Windows-11-10.0.26200-SP0; Intel64 Family 6 Model 140 Stepping 1, GenuineIntel.

Input-file SHA-256 hashes and complete numeric aggregates are retained in summary.json.
