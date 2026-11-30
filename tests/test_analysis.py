"""Independent arithmetic and finite-distribution checks for the analysis."""

import math
import unittest

from scheduling_channel.analysis import (
    _binomial_weights, bucket_statistics, clopper_pearson, entropy_bits,
    ideal_pair_statistics, one_sided_upper, recommended_cutoff, theoretical_bounds,
)


class ParameterTests(unittest.TestCase):
    def test_factorial_entropy(self):
        self.assertEqual(entropy_bits(1), 0.0)
        self.assertEqual(entropy_bits(2), 1.0)
        self.assertAlmostEqual(entropy_bits(20), 61.07738392090622, places=12)

    def test_recommended_rate_table(self):
        expected = {1: 17, 2: 41, 4: 183, 6: 747, 8: 3005}
        for bits, cutoff in expected.items():
            with self.subTest(bits=bits):
                self.assertEqual(recommended_cutoff(chunk_bits=bits), cutoff)
                self.assertLessEqual(128 * (1 - 2 ** -bits) ** cutoff, 1e-3)
                self.assertGreater(128 * (1 - 2 ** -bits) ** (cutoff - 1), 1e-3)

    def test_main_bounds_and_denominators(self):
        result = theoretical_bounds()
        self.assertEqual(result["support_size"], 2432902008176640000)
        self.assertEqual(result["payload_bits"], 128)
        self.assertEqual(result["fixed_candidate_draws"], 23424)
        self.assertAlmostEqual(result["nominal_utilization"], .0654906897318966, places=14)
        self.assertAlmostEqual(result["cutoff_bound"], .0009505031288419274, places=14)
        self.assertAlmostEqual(result["collision_bound"] / 3.5190369243093645e-12, 1, places=12)
        self.assertLess(result["recovery_error_bound_without_prf"], .001)
        self.assertAlmostEqual(result["bits_per_raw_candidate"], 128 / 23424)
        self.assertAlmostEqual(result["source_entropy_utilization"],
                               result["nominal_utilization"] / (4 * 183))
        self.assertGreater(result["ideal_expected_early_stop_draws"], 2047.98)
        self.assertLess(result["ideal_expected_early_stop_draws"], 2048)

    def test_vacuous_bound_is_explicit(self):
        result = theoretical_bounds(n=4)
        self.assertGreater(result["collision_bound_unclipped"], 1)
        self.assertEqual(result["collision_bound"], 1)
        self.assertEqual(result["recovery_error_bound_without_prf"], 1)

    def test_large_chunk_width_does_not_stall_rounding_correction(self):
        cutoff = recommended_cutoff(chunk_bits=256)
        self.assertIsInstance(cutoff, int)
        self.assertGreater(cutoff, 2**256)
        self.assertLess(cutoff, 20 * 2**256)

    def test_invalid_parameters(self):
        for invalid in (0, -1, True, 2.5):
            with self.assertRaises(ValueError):
                entropy_bits(invalid)
        for epsilon in (0, 1, -1, float("nan"), True):
            with self.assertRaises(ValueError):
                recommended_cutoff(epsilon_f=epsilon)
        with self.assertRaises(ValueError):
            theoretical_bounds(n=1)
        with self.assertRaises(ValueError):
            recommended_cutoff(chunk_bits=257)


class FiniteSourceTests(unittest.TestCase):
    def test_binomial_recurrence_against_direct_small_distribution(self):
        for n in (0, 1, 5, 30):
            for p in (0, .01, .0625, .3, .5, .99, 1):
                weights = _binomial_weights(n, p)
                self.assertAlmostEqual(math.fsum(weights), 1.0, places=14)
                for k, actual in enumerate(weights):
                    expected = math.comb(n, k) * p ** k * (1-p) ** (n-k)
                    self.assertAlmostEqual(actual, expected, places=13)

    def test_large_binomial_mean_and_normalization(self):
        weights = _binomial_weights(40320, 1/16)
        self.assertAlmostEqual(math.fsum(weights), 1, places=14)
        self.assertAlmostEqual(math.fsum(k*w for k, w in enumerate(weights)), 2520, places=10)

    def test_bucket_endpoints_and_no_selection(self):
        self.assertEqual(bucket_statistics(24, 0, 183),
                         {"proposal_error": 1.0, "collision_probability": 1/24})
        self.assertEqual(bucket_statistics(24, 24, 183),
                         {"proposal_error": 0.0, "collision_probability": 1/24})
        # With one draw, first-match/fallback always returns that draw.
        for size in range(25):
            self.assertAlmostEqual(bucket_statistics(24, size, 1)["collision_probability"], 1/24)

    def test_bucket_formula_by_enumerating_candidate_sequences(self):
        # Independent check: enumerate all 3**2 candidate pairs for each
        # proposal, then square the resulting output probabilities.
        import itertools
        counts = [0, 0, 0]
        for first, second in itertools.product(range(3), repeat=2):
            chosen = first if first == 0 else second
            counts[chosen] += 1
        expected_error = (counts[1] + counts[2]) / 9
        expected_collision = sum((count/9)**2 for count in counts)
        result = bucket_statistics(3, 1, 2)
        self.assertAlmostEqual(result["proposal_error"], expected_error)
        self.assertAlmostEqual(result["collision_probability"], expected_collision)

    def test_ideal_values_from_plan(self):
        expected = {
            4: (.2126173, .5353432),
            5: (.00236876, .1545534),
            6: (.0000303274, .02270475),
            8: (.00000763276, .000396967),
        }
        for n, (error, collision) in expected.items():
            with self.subTest(n=n):
                result = ideal_pair_statistics(n)
                self.assertAlmostEqual(result["mean_proposal_error"], error, delta=6e-8)
                self.assertAlmostEqual(result["covert_collision_probability"], collision, delta=6e-8)
                self.assertAlmostEqual(result["honest_collision_probability"], 1/math.factorial(n))
                self.assertAlmostEqual(result["pair_total_variation"], collision - 1/math.factorial(n), delta=6e-8)

    def test_bad_bucket_and_large_enumeration(self):
        with self.assertRaises(ValueError):
            bucket_statistics(24, 25, 2)
        with self.assertRaises(ValueError):
            ideal_pair_statistics(9)


class ConfidenceIntervalTests(unittest.TestCase):
    def test_zero_and_all_events_have_closed_form_limits(self):
        self.assertEqual(clopper_pearson(0, 1), (0, .975))
        self.assertAlmostEqual(clopper_pearson(1, 1)[0], .025)
        self.assertEqual(clopper_pearson(1, 1)[1], 1)
        self.assertAlmostEqual(one_sided_upper(0, 1000), .0029912495450953314, places=14)
        self.assertAlmostEqual(one_sided_upper(0, 30), .09503385285530419, places=14)
        self.assertEqual(one_sided_upper(10, 10), 1)

    def test_known_exact_interval(self):
        # Clopper--Pearson limits for 5/10, independently tabulated via beta
        # quantiles; a Wald interval would give different limits.
        low, high = clopper_pearson(5, 10)
        self.assertAlmostEqual(low, .18708602844739852, places=12)
        self.assertAlmostEqual(high, .8129139715526015, places=12)

    def test_symmetry_and_tail_equations(self):
        for events, trials in ((1, 1000), (17, 100), (999, 1000)):
            low, high = clopper_pearson(events, trials)
            reflected = clopper_pearson(trials-events, trials)
            self.assertAlmostEqual(low, 1-reflected[1], places=12)
            self.assertAlmostEqual(high, 1-reflected[0], places=12)
            self.assertAlmostEqual(math.fsum(_binomial_weights(trials, low)[events:]), .025, places=10)
            self.assertAlmostEqual(math.fsum(_binomial_weights(trials, high)[:events+1]), .025, places=10)
            upper = one_sided_upper(events, trials)
            self.assertAlmostEqual(math.fsum(_binomial_weights(trials, upper)[:events+1]), .05, places=10)

    def test_bad_counts_and_confidence(self):
        for events, trials in ((0, 0), (-1, 5), (6, 5), (True, 5), (1, 2.5)):
            with self.assertRaises(ValueError):
                clopper_pearson(events, trials)
        with self.assertRaises(ValueError):
            one_sided_upper(0, 5, confidence=1)


if __name__ == "__main__":
    unittest.main()
