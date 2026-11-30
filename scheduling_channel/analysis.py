"""Analytic quantities for the uniform-schedule experiment, using only Python.

The factorial entropy and finite-source expressions are mathematical properties
of the specified source. Their floating-point evaluations are not measurements.
The security bounds additionally assume a secure keyed pseudorandom function
(PRF), independent source draws, and the stated content-only moderator model.

The statistical functions use the Clopper--Pearson construction for independent
Bernoulli trials. A complete session, rather than a correlated bit or round
within a session, is the trial for a complete-payload recovery interval.
"""

from __future__ import annotations

import math
from collections.abc import Callable


def _integer(name: str, value: int, minimum: int = 1) -> None:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")


def _probability(name: str, value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value < 1:
        raise ValueError(f"{name} must be strictly between 0 and 1")


def entropy_bits(n: int) -> float:
    """Return log2(n!), both Shannon and min-entropy of a uniform schedule.

    Student identities and slot order are fixed public setup. Canonical
    serialization is injective, so it does not change the entropy.
    """
    _integer("n", n)
    return math.log2(math.factorial(n))


def recommended_cutoff(
    rounds: int = 32,
    probes: int = 4,
    chunk_bits: int = 4,
    epsilon_f: float = 1e-3,
) -> int:
    """Smallest integer L with Q * (1 - 2**(-r))**L <= epsilon_f.

    This budgets the ideal fresh-label cutoff event only. It excludes the
    source-collision and PRF terms required for a real-protocol guarantee.
    """
    for name, value in (("rounds", rounds), ("probes", probes), ("chunk_bits", chunk_bits)):
        _integer(name, value)
    _probability("epsilon_f", epsilon_f)
    if chunk_bits > 256:
        raise ValueError("chunk_bits cannot exceed the HMAC-SHA-256 output width")
    log_failure = math.log1p(-2.0 ** -chunk_bits)
    log_target = math.log(epsilon_f) - math.log(rounds * probes)
    cutoff = math.ceil(log_target / log_failure)
    if cutoff >= 2**52:
        # Adjacent huge integers become indistinguishable in binary64. Avoid
        # a one-at-a-time rounding correction that could otherwise stall for
        # an enormous (but valid) chunk width. Decimal is also standard-library.
        from decimal import Decimal, ROUND_CEILING, localcontext
        with localcontext() as context:
            context.prec = max(100, chunk_bits + len(str(rounds * probes)) + 60)
            one = Decimal(1)
            probability = one / (Decimal(2) ** chunk_bits)
            numerator = (Decimal(rounds * probes) / Decimal(str(epsilon_f))).ln()
            denominator = -(one - probability).ln()
            return int((numerator / denominator).to_integral_value(rounding=ROUND_CEILING))
    # Guard the boundary against the final floating-point division rounding.
    while cutoff * log_failure > log_target:
        cutoff += 1
    while cutoff > 1 and (cutoff - 1) * log_failure <= log_target:
        cutoff -= 1
    return cutoff


def theoretical_bounds(
    n: int = 20,
    rounds: int = 32,
    probes: int = 4,
    chunk_bits: int = 4,
    cutoff: int = 183,
) -> dict:
    """Return exact-source entropy and sufficient finite-parameter bounds.

    Distinct turns have distinct PRF domains, so collisions can be counted
    separately within each of ``rounds`` turns with at most ``probes`` queries.
    The min-entropy is log2(n!), making the refined collision expression
    ``rounds * choose(probes * cutoff, 2) / n!``. A value above one is vacuous.

    Covertness advantage is at most collision_bound + PRF advantage. Recovery
    loss is at most cutoff_bound + collision_bound + PRF advantage relative
    to honest completion. No numerical value for PRF advantage is asserted.
    """
    _integer("n", n, 2)
    for name, value in (("rounds", rounds), ("probes", probes),
                        ("chunk_bits", chunk_bits), ("cutoff", cutoff)):
        _integer(name, value)
    if chunk_bits > 256:
        raise ValueError("chunk_bits cannot exceed 256")
    support = math.factorial(n)
    entropy = math.log2(support)
    query_budget = rounds * probes
    probability_match = 2.0 ** -chunk_bits
    log_no_match = cutoff * math.log1p(-probability_match)
    proposal_cutoff = math.exp(log_no_match)
    cutoff_bound = min(1.0, query_budget * proposal_cutoff)
    collision_unclipped = rounds * math.comb(probes * cutoff, 2) / support
    collision_bound = min(1.0, collision_unclipped)
    raw_draws = query_budget * cutoff
    return {
        "support_size": support,
        "entropy_bits_per_schedule": entropy,
        "reference_entropy_bits_per_session": rounds * entropy,
        "nominal_utilization": chunk_bits / entropy,
        "payload_bits": rounds * chunk_bits,
        "proposal_budget": query_budget,
        "fixed_candidate_draws": raw_draws,
        "cutoff_bound": cutoff_bound,
        "collision_bound": collision_bound,
        "collision_bound_unclipped": collision_unclipped,
        "recovery_error_bound_without_prf": min(1.0, cutoff_bound + collision_bound),
        "ideal_expected_early_stop_draws": (
            query_budget * -math.expm1(log_no_match) / probability_match
        ),
        "bits_per_raw_candidate": chunk_bits / (probes * cutoff),
        "source_entropy_utilization": chunk_bits / (probes * cutoff * entropy),
        "qualification": (
            "Analytic bounds, not observed rates. Add PRF distinguishing advantage. "
            "Independent honest draws and a frozen-state sampling/selection moderator "
            "are assumed; timing and internal work are excluded from its view. "
            "Nominal utilization divides by unmoderated reference entropy."
        ),
    }


def bucket_statistics(support_size: int, bucket_size: int, cutoff: int) -> dict:
    """Exact conditional proposal error and two-proposal collision expression.

    At a frozen context the deterministic decoder assigns ``bucket_size`` of
    the ``support_size`` equiprobable messages to the target chunk. Rejection
    sampling returns a uniform matching message with mass 1-a, or a uniform
    nonmatching message with mass a, where a=(1-bucket_size/support_size)**L.
    The two proposals use independent source draws but the SAME decoder and
    target. Endpoint buckets return the original uniform source.
    """
    _integer("support_size", support_size)
    _integer("bucket_size", bucket_size, 0)
    _integer("cutoff", cutoff)
    if bucket_size > support_size:
        raise ValueError("bucket_size cannot exceed support_size")
    if bucket_size == 0:
        error = 1.0
        collision = 1.0 / support_size
    elif bucket_size == support_size:
        error = 0.0
        collision = 1.0 / support_size
    else:
        log_error = cutoff * math.log1p(-bucket_size / support_size)
        error = math.exp(log_error)
        correct = -math.expm1(log_error)
        collision = correct * correct / bucket_size + error * error / (support_size - bucket_size)
    return {"proposal_error": error, "collision_probability": collision}


def _binomial_weights(trials: int, probability: float) -> list[float]:
    """Normalized binomial PMF evaluated by recurrence outward from its mode.

    Starting with weight 1 at the mode avoids factorial overflow and avoids
    underflow of an endpoint PMF when n is large. Neighboring relative weights
    decrease toward the tails. Normalization with fsum gives their numerical
    probabilities. Extreme tail underflow is harmless for the ordinary 95%
    confidence limits and finite-source expectations used in this experiment.
    """
    _integer("trials", trials, 0)
    if not 0 <= probability <= 1 or not math.isfinite(probability):
        raise ValueError("probability must be in [0,1]")
    weights = [0.0] * (trials + 1)
    if probability == 0:
        weights[0] = 1.0
        return weights
    if probability == 1:
        weights[-1] = 1.0
        return weights
    mode = min(trials, math.floor((trials + 1) * probability))
    weights[mode] = 1.0
    odds = probability / (1.0 - probability)
    for k in range(mode, trials):
        weights[k + 1] = weights[k] * (trials - k) / (k + 1) * odds
    for k in range(mode, 0, -1):
        weights[k - 1] = weights[k] * k / (trials - k + 1) / odds
    total = math.fsum(weights)
    return [weight / total for weight in weights]


def ideal_pair_statistics(n: int, chunk_bits: int = 4, cutoff: int = 183) -> dict:
    """Finite-sum predictions for the hidden ideal random-function experiment.

    For a fixed independent target, its bucket size S has Binomial(n!,2**-r)
    distribution. We average the exact conditional formulas over S. This is
    a complete finite sum, evaluated to floating-point precision, not a Monte
    Carlo estimate. It is deliberately restricted to n<=8 (40,320 messages).

    Averaging over a hidden random function makes all equal ordered pairs
    equally likely, and likewise all unequal ordered pairs. Consequently the
    equality-test advantage equals the total variation distance for this
    TWO-PROPOSAL view. This is not a fixed-known-key or multi-turn TV claim.
    A real HMAC implementation additionally relies on its PRF assumption.
    """
    _integer("n", n)
    if n > 8:
        raise ValueError("finite ideal-pair enumeration is restricted to n <= 8")
    _integer("chunk_bits", chunk_bits)
    _integer("cutoff", cutoff)
    if chunk_bits > 256:
        raise ValueError("chunk_bits cannot exceed 256")
    support = math.factorial(n)
    weights = _binomial_weights(support, 2.0 ** -chunk_bits)
    errors = []
    collisions = []
    for size, weight in enumerate(weights):
        if weight:
            conditional = bucket_statistics(support, size, cutoff)
            errors.append(weight * conditional["proposal_error"])
            collisions.append(weight * conditional["collision_probability"])
    covert_collision = math.fsum(collisions)
    honest_collision = 1.0 / support
    return {
        "n": n,
        "support_size": support,
        "chunk_bits": chunk_bits,
        "cutoff": cutoff,
        "mean_proposal_error": math.fsum(errors),
        "covert_collision_probability": covert_collision,
        "honest_collision_probability": honest_collision,
        "pair_total_variation": abs(covert_collision - honest_collision),
        "binomial_probability_sum": math.fsum(weights),
        "qualification": (
            "Finite ideal hidden-random-function calculation in floating-point "
            "arithmetic, not measured HMAC performance. TV applies only to two "
            "frozen-state proposals averaged over the hidden random function."
        ),
    }


def _counts(events: int, trials: int) -> None:
    _integer("trials", trials)
    _integer("events", events, 0)
    if events > trials:
        raise ValueError("events cannot exceed trials")


def _invert_increasing(function: Callable[[float], float], target: float) -> float:
    """Bisection of a monotone binomial tail, with a fixed numerical tolerance."""
    low, high = 0.0, 1.0
    for _ in range(64):
        middle = (low + high) / 2.0
        if function(middle) < target:
            low = middle
        else:
            high = middle
        if high - low <= 2e-14:
            break
    return (low + high) / 2.0


def _survival(at_least: int, trials: int, probability: float) -> float:
    return math.fsum(_binomial_weights(trials, probability)[at_least:])


def clopper_pearson(successes: int, trials: int, confidence: float = .95) -> tuple[float, float]:
    """Two-sided exact-binomial confidence interval, numerically inverted.

    'Exact' describes its conservative finite-sample coverage, not exact real
    arithmetic. Limits invert binomial tails to about 2e-14 absolute tolerance.
    There is no Wald/normal approximation, so zero/all successes are valid.
    """
    _counts(successes, trials)
    _probability("confidence", confidence)
    alpha_half = (1.0 - confidence) / 2.0
    if successes == 0:
        low = 0.0
    elif successes == trials:
        low = math.exp(math.log(alpha_half) / trials)
    else:
        low = _invert_increasing(lambda p: _survival(successes, trials, p), alpha_half)
    if successes == trials:
        high = 1.0
    elif successes == 0:
        high = -math.expm1(math.log(alpha_half) / trials)
    else:
        high = _invert_increasing(lambda p: _survival(successes + 1, trials, p), 1.0 - alpha_half)
    return low, high


def one_sided_upper(events: int, trials: int, confidence: float = .95) -> float:
    """Exact-binomial one-sided upper confidence limit on an event probability.

    For session-failure reporting pass the number of failed sessions, not the
    number of successful ones. At zero events this is 1-(1-confidence)**(1/n).
    """
    _counts(events, trials)
    _probability("confidence", confidence)
    if events == trials:
        return 1.0
    if events == 0:
        return -math.expm1(math.log1p(-confidence) / trials)
    return _invert_increasing(lambda p: _survival(events + 1, trials, p), confidence)
